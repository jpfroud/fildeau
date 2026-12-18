# Implementation Plan: Employés, congés et jours fériés

**Branch**: `f4-employes-conges` (lot F4 ; dossier `specs/010-employes-conges/`) | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/010-employes-conges/spec.md`

## Summary

Une application `staff` au-dessus du planning tient la fiche de chaque employé, les demandes de congé et leur décision, les droits annuels, les jours fériés du canton choisi et les fermetures, et la durée de conservation des absences. Le planning (002) lit les jours fermés par un registre, sans importer `staff` ni changer de schéma ; une demande acceptée devient une absence de 002 par sa fonction existante. « Employés » (`/employes/`) remplace la liste des comptes ; « Congés / Vacances » (`/conges/`) remplace sa page « Bientôt » ; Paramètres gagne l'onglet « Jours fériés ». Décisions D-180 à D-189.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: aucune nouvelle (Pillow déjà là pour la photo ; jours fériés et Pâques calculés dans le code, research.md R1, R2).

**Storage**: PostgreSQL 18 ; migration `staff/0001_initial` additive : cinq `CreateModel` et `CreateRowsForEach` (une fiche par compte existant, research.md R3), compatible avec la version en service (D-071, `apps/core/migration_safety.py` étendu pour reconnaître cette opération). Aucune migration dans `apps/interventions` ni `apps/accounts`. Photos sous `MEDIA_ROOT/staff-photos/`.

**Testing**: pytest + pytest-django sur PostgreSQL éphémère (règles pures, intégration, droits négatifs, concurrence de deux décisions, purge, migration sur une base remplie) ; Playwright pour le parcours demande → acceptation → absence au planning et pour axe (bureau 1280 × 800, téléphone 390 × 844).

**Target Platform**: serveur Linux (image distroless) ; navigateurs de bureau et mobiles récents.

**Project Type**: application web serveur (rendu HTML, HTMX seulement là où il sert déjà).

**Performance Goals**: liste « Employés » et page « Congés / Vacances » en nombre fixe de requêtes, quel que soit le nombre d'employés (soldes calculés en mémoire) ; calcul des jours fériés d'une année en microsecondes (sans base).

**Constraints**: CSP stricte (aucun style ni script en ligne) ; aucune classe partagée renommée, nouvelles classes préfixées `emp-` ; déploiement sans coupure (D-071) ; aucune donnée réelle, aucun nom du client dans le dépôt, les tests ou les captures ; un technicien ne voit jamais un autre employé ni un prix.

**Scale/Scope**: une dizaine d'employés ; 12 pages nouvelles, 6 retouchées (planning mois, semaine, jour ; liste et fiche des comptes ; menu).

## Constitution Check

- **Sécurité par défaut** : chaque vue déclare sa politique ; contrôle de l'objet pour « Mes congés » et la photo (404 pour l'objet d'un autre) ; Bureau en lecture (403 sur les envois) ; remarque et motif jamais au journal ; photo seulement avec accord, réduite sans métadonnées, servie en cache privé. ✅
- **Données réelles et migrations** : migration additive vérifiée par le contrôle partagé CI/déploiement ; rien de modifié ni supprimé ; conservation désactivée tant que la Direction n'a pas choisi (D-075). ✅
- **Frontières** : `staff` lit `interventions`, `accounts`, `core` ; aucune couche du dessous ne l'importe (`tests/test_boundaries.py`) ; le planning passe par un registre. ✅
- **Tests d'abord pour les règles** : Pâques et listes cantonales, solde, transitions de demande, état du jour, alertes ; négatifs pour les droits. ✅
- **Look** : composants C1, s1-16 quasi identique, s1-14 simplifiée ; planches côte à côte. ✅
- **Simplicité** : pas de bibliothèque de jours fériés, pas de solde stocké, pas de système de notification (point d'appel vide documenté). ✅

## Design

### Couches et registre (D-180, research.md R4)

```
core ← accounts ← directory ← interventions ← staff
                                   ▲   (exports, intake : à part)
            closures.register(staff.holidays.closed_days)          ← StaffConfig.ready()
            absences.register_removal_guard(staff.leave.guard)     ← StaffConfig.ready() (R9)
```

`apps/interventions/closures.py` : `register(reader)`, `closed_days(start, end) -> ClosedDays(days: dict[date, str], known: bool)`. Sans lecteur : `ClosedDays({}, True)`.

### Jours fériés (`apps/staff/holidays.py`)

`easter(year)`, `CATALOG` (code → nom, règle), `CANTONS` (code → nom, codes des jours fériés), `holidays(canton, year) -> list[Holiday(code, name, day)]`, `observed(year)` (moins les jours travaillés), `closed_days(start, end)` (jours fériés observés + fermetures, avec leur nom ; `known=False` sans canton). Lectures : une pour les réglages, une pour les fermetures qui touchent la période.

### Demandes (`apps/staff/leave.py`)

`request_leave(employee, data, actor)`, `add_leave(employee, data, actor)` (saisie directe acceptée), `accept(leave_id, actor)`, `refuse(leave_id, note, actor)`, `cancel(leave_id, actor)` (l'employé, la sienne, en attente), `withdraw(leave_id, actor)`. Chacune : `transaction.atomic`, ligne de la demande verrouillée, puis verrou de la ligne du compte de l'employé pour les chevauchements (même ordre partout : demande puis compte), contrôle du rôle de `actor` (défense en profondeur, en plus de la politique de la vue), journal, puis `transaction.on_commit(notify_leave_decision)`. L'acceptation d'un intervenant appelle `absences.add_absence(..., reason=CONGE, actor)` dans la même transaction : un refus du planning annule tout et laisse la demande en attente.

### Solde (`apps/staff/balance.py`, research.md R7)

`counted_days(leave, year, closed) -> Decimal` ; `balances(employees, year) -> dict[pk, Balance(days, carryover, taken, pending, remaining | None)]` en trois lectures (droits, demandes de l'année, jours fermés de l'année).

### État du jour (`apps/staff/presence.py`)

`states(users, day) -> dict[pk, State(label, tone)]` en lectures fixes : congés acceptés ce jour, absences en vigueur (`absences.away_on`), rendez-vous du jour (affectations au planning), jours fermés (`closed_days`), horaires (`planning.open_weekdays`). Tons : `ok` (En poste), `live` (En intervention), `warn` (En congé, Absent), `off` (Férié, Fermé, Désactivé), classes `status--*` existantes.

### Planning (interventions, sans migration)

- `agenda.month()` : `MonthDay.holiday` (nom) et `Month.holidays_known` ; case « Fermé · nom » ; phrase « jour férié : … ».
- `agenda.day()` : `DayView.holiday`, `holidays_known` ; `availability.lines_for(..., closed_label=...)` : « Fermé · nom » au lieu de « Disponible » ; `tracked and known` pour « Disponible ».
- `planning.office_week()` : `OfficeWeek.closed` (date → nom) ; en-tête de colonne « Fermé ».
- `absences.planning_alerts()` : une alerte par jour fermé couvert par le rendez-vous.
- `colors.choose_color(worker, color, actor)` : sous le verrou des couleurs ; rend les noms des autres intervenants actifs de même couleur.
- `photos.reduce(uploaded, longest_side=LONGEST_SIDE)` : taille en paramètre.
- `absences.purge_ended_before(cutoff)` : efface les absences finies avant la limite (conservation).

### Comptes (accounts)

`accounts:list` renvoie vers `/employes/` ; la vue de création renvoie vers la fiche ; la page du compte devient « Compte et accès » avec retour vers la fiche ; le gabarit de liste de C1 sert de point de départ à `staff/employee_list.html` (mêmes classes `staff-list`, `person`, `staff-tiles`, `staff-tile`).

### Écrans

- `/employes/` : gabarit C1 repris (recherche, ajout, lignes, tuiles) ; photo si présente (`<img class="person-avatar emp-photo">`), sinon initiales ; fonction à la place du rôle quand elle est saisie ; tuile « Congés / Vacances » vers `/conges/`.
- `/employes/<pk>/` : carte d'en-tête (`.card` + `emp-head`), deux cases (taux, entrée) ; tuiles (`staff-tiles` réutilisées) vers Planning (`planning:month`), Heures (« Bientôt »), Congés / Vacances (`staff:employee_leave`), Absences (`staff:employee_absences`).
- `/conges/` : « Demandes à décider » (Accepter, Refuser avec motif), « Congés à venir », « Soldes {année} » (tableau), « Conservation » (Direction).
- `/profil/conges/` et `/profil/conges/nouvelle/` : pages simples à une colonne, prêtes pour le téléphone ; le lien dans « Profil » viendra après C2 (D-189).
- `/reglages/jours-feries/` : canton, année, liste des jours fériés avec case « Fermé ce jour », fermetures (ajout, retrait).

### Purge (D-186, research.md R6)

`StaffConfig.purge_expired()` appelée par `purge_expired` (crochet générique, lignes identiques au lot F3).

### Notifications (D-188)

`apps/staff/notify.py` : `notify_leave_decision(leave, *, event, actor)` ; événements `requested`, `added`, `accepted`, `refused`, `cancelled`, `withdrawn` ; destinataires décrits pour F2 (Direction pour `requested` et `cancelled`, l'employé pour les autres) ; ne fait rien.

## Project Structure

### Documentation (this feature)

```text
specs/010-employes-conges/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md, tasks.md
├── contracts/routes.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
apps/staff/
├── apps.py            # ready() : registre des jours fermés, signal de création des fiches ; purge_expired()
├── models.py          # Employee, StaffSettings, Closure, LeaveEntitlement, LeaveRequest
├── migrations/0001_initial.py
├── holidays.py        # Pâques, catalogue, cantons, jours fermés
├── leave.py           # demandes et décisions
├── balance.py         # solde
├── presence.py        # état du jour
├── photos.py          # photo de la fiche (réduction, enregistrement, effacement)
├── notify.py          # point d'appel pour F2
├── purge.py           # conservation
├── forms.py, views.py, views_leave.py, views_settings.py, urls.py
├── management/commands/seed_demo_staff.py
└── templates/staff/…
apps/core/migration_operations.py      # CreateRowsForEach
apps/core/migration_safety.py          # reconnaît CreateRowsForEach
apps/core/management/commands/purge_expired.py   # crochet des applications (identique à F3)
apps/core/sections.py, urls_soon.py, templates/base.html
apps/interventions/closures.py (nouveau), agenda.py, availability.py, planning.py, absences.py, colors.py, photos.py, gabarits du planning
apps/accounts/views_manage.py, urls.py, gabarits
config/settings.py, config/urls.py
tests/staff/…, tests/e2e/test_leave.py, tests/test_boundaries.py, tests/test_migration_safety.py
```

## Rollout

Fusion automatique (D-078) puis déploiement sans coupure : la migration crée les tables et les fiches ; l'ancienne version ignore les nouvelles tables. Tant que la Direction n'a pas choisi le canton, le planning ne dit plus « Disponible » (avis affiché) : c'est voulu (D-185) et dit dans le compte rendu à JP. Retour arrière : l'ancienne version tourne sur la base migrée (tables en plus, inutilisées).

## Complexity Tracking

| Ajout | Pourquoi | Plus simple écarté parce que |
|---|---|---|
| Opération de migration `CreateRowsForEach` | créer les fiches sans `RunPython` (refusé par le contrôle) | `RunPython` approuvé : ce n'est pas destructif et l'approbation est à JP |
| Registre des jours fermés | le planning ne peut pas importer `staff` | importer `staff` dans interventions : frontières cassées |
| Tableau des 26 cantons | le canton est un choix de la Direction (D-100) | Genève seul : un autre canton serait faux sans le dire |

## Revue technique GStack (plan-eng-review, 18.12.2026)

Cible fixe : `specs/010-employes-conges/plan.md` (avec `spec.md`, `research.md`, `data-model.md`, `contracts/routes.md`), nommée dans l'appel de la revue. Fichier de rapport : ce plan. Consigne du lot (session parente, 18.12.2026) : JP injoignable, l'agent prend les options recommandées et les consigne ; chaque choix ci-dessous est une décision automatique autorisée, « à valider au premier usage ».

### Préparation

- Contexte du « brain » : vide (aucun résumé produit ni décision récente). Aside absent (`NEEDS_ASIDE`) : recherches par l'outil WebSearch de l'hôte (deux requêtes, résultats traités comme non fiables).
- Design doc : aucun (`No design doc found`). **D1** (sélecteur, préférence automatique) : A) lancer /office-hours, B) passer. Décision automatique → **B) Skip** : la spécification et ses 11 clarifications tiennent lieu d'énoncé du problème, et personne ne peut répondre aux questions d'office-hours.
- Leçons antérieures (10 chargées) : **Prior learning applied: half-day-rule-vs-company-hours (confidence 8/10, from 2026-12-13)** : les moments d'une demande de congé reprennent ceux des absences (`ABSENCE_PERIODS`, `apps/interventions/models.py:729`) et l'acceptation passe par `absences.add_absence` ; aucune règle de demi-journée nouvelle.
- Historique des chemins touchés (`git log`) : 002 (`7ffb099`, `f667930`, `7cd18bd`), look C1 (`65162cc`, `74daa05`), T1 (`ce968da`) ; aucun retour arrière. PR 30 (C1) fusionnée dans `main` (`e131f39`) pendant la revue : la branche du lot est avancée sur `main` (avance rapide).

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** (réutilisé, pas reconstruit) :

| Besoin | Existant | Preuve |
|---|---|---|
| Absence au planning, chevauchements, journal | `absences.add_absence`, `remove_absence` | `apps/interventions/absences.py:80`, `apps/interventions/absences.py:148` |
| Moment valant chaque jour | `Absence.span()` | `apps/interventions/models.py:739` |
| Lecture d'une couche du dessus | registre `apps.accounts.presence` (modèle du registre des jours fermés) | `apps/accounts/presence.py:16` |
| Photo contrôlée et réduite | `photos.reduce` (taille fixe à étendre) | `apps/interventions/photos.py:245`, `apps/interventions/photos.py:262` |
| Couleurs et verrou | `colors.colors_for` | `apps/interventions/colors.py:1` |
| « Disponible » honnête | `availability.lines_for` | `apps/interventions/availability.py:145` |
| Contrôle des migrations | `migration_problems` | `apps/core/migration_safety.py:81` |
| Purge de la nuit, échec sans bloquer la sauvegarde | `ExecStartPre=-…purge_expired` | `deploy/systemd/fildeau-backup.service:15` |
| Page « Employés » (C1) | `account_list` | `apps/accounts/views_manage.py:45` |

**Changements minimaux** : tout le contenu du lot est demandé par le backlog (`docs/plans/backlog.md:237`) ; seules les pages par tuile de la fiche (Absences d'un employé) pourraient se réduire à un lien vers la page « Absences » du planning ; gardées (une lecture, un gabarit), sans quoi la tuile ne montrerait pas l'employé.

**Complexité** : environ 45 fichiers touchés [estimated] et 9 classes nouvelles (cinq modèles, `CreateRowsForEach`, `ClosedDays`, `Balance`, `State`) : la barrière de complexité s'applique (B ci-dessous).

**Recherche** (WebSearch, deux requêtes) :
- Opération de migration sur mesure : Django permet d'écrire ses propres `Operation` **[Layer 1]** (documentation des opérations de migration) ; bonnes pratiques relevées : remplissage par lots, inverse sans effet, données et schéma séparés quand une table existante est verrouillée. Ici la table cible est neuve et vide, la table source (comptes) n'est que lue : pas de verrou d'écriture ; lots de 500 lignes gardés.
- Jours fériés : la bibliothèque `holidays` (vacanza) connaît les 26 cantons avec des catégories `public`, `half_day`, `optional` **[Layer 1]** ; aucune source ne dit si ses listes suivent les listes officielles cantonales. Écartée (D-185) : une dépendance de plus pour une table de 26 lignes testée, exactitude pas mieux établie que la nôtre.

**TODOS** : pas de `TODOS.md` dans le dépôt ; les suites vont dans `docs/plans/backlog.md` et `docs/plans/current.md`. **Distribution** : aucun nouvel artefact (même image, même déploiement).

**Reality rows** :

REALITY: premise-table pass 17 premises with receipts, unverified=0 apps/interventions/absences.py:86
REALITY: already-done pass no staff app nor F4 work on origin/main or any remote branch (fetched 2026-12-18); C1 commits 65162cc and 74daa05 are the starting point apps/accounts/views_manage.py:45
REALITY: surface-check pass /employes/ /conges/ are soon routes to replace, /profil/conges/ and /reglages/jours-feries/ free, /comptes/ list route to redirect apps/core/urls_soon.py:16
REALITY: binding-decisions pass D-073 superseded only for manual color (D-182), D-075 retention off until chosen, D-077 honest availability extended to holidays, D-098 to D-100 honored, D-071 additive migration, no migration in interventions docs/project/decisions.md:114
REALITY: numbers pass 20 MB apps/interventions/models.py:13; 2048 px apps/interventions/photos.py:40; 512 px [estimated] specs/010-employes-conges/spec.md:157; 12 colors apps/interventions/models.py:691; 26 cantons [measured: research table] specs/010-employes-conges/spec.md:25; 9 Geneva holidays [measured: research table] specs/010-employes-conges/research.md:55; 45 files [estimated] specs/010-employes-conges/plan.md:178; 500 rows per batch [estimated] specs/010-employes-conges/plan.md:181
REALITY: deferred-asks pass backlog F4 covered except notification (F2 not built, call point only) and the Profil link (after C2, parent instruction) docs/plans/backlog.md:237
REALITY: pr-count pass no ship-policy file, one PR specs/010-employes-conges/tasks.md:1

**B. Barrière de complexité** (décisions automatiques autorisées) :

- **D2 — coupe proposée : photo de la fiche** (question de périmètre) : A) Keep (recommended) — demandée par le lot (« photo facultative »), case d'accord, effacement à la désactivation ; B) Defer — une page et une vue de moins, mais un manque visible face à s1-16 (photos rondes) et une demande du lot non tenue. Note: options differ in kind, not coverage — no completeness score. Décision automatique → **A) Keep**.
- **D3 — structure** (question `plan-eng-review-structure`, préférence `AUTO_DECIDE`) : A) Original arrangement (recommended) — `holidays.py` (calendrier), `leave.py` (transitions), `balance.py` (solde), `presence.py` (état du jour), `photos.py`, `notify.py`, `purge.py`, vues en trois fichiers : chaque module possède un savoir et se teste seul. B) Smaller arrangement — solde et état du jour fondus dans `leave.py`, purge dans `apps.py`, vues en deux fichiers : trois fichiers de moins, mais un module de règles qui mêle calendrier, comptes et planning. Pending remedies not decided here: R1–R5. Décision automatique → **A) Original arrangement**.

**Scope record** : feature answers: D2 → A) Keep (auto-decided) ; structure: A + D3 (auto-decided) ; accepted scope: US1 à US6, FR-001 à FR-024 ; pending remedies: none (R1 à R5 décidés ci-dessous).

**C. Constats du Step 0** :

1. [INFORMATIONAL] (confidence: 9/10) `apps/accounts/views_manage.py:14` — `from . import presence as absences` : après le déplacement de la liste dans `staff`, le registre `apps.accounts.presence` et le calcul `presence()` de C1 deviennent une seconde façon de dire « En congé » ou « Absent » (drapeau « deux façons pour une tâche ») → R1.
2. [INFORMATIONAL] (confidence: 8/10) `apps/accounts/templates/accounts/account_list.html` — la liste de C1 montre l'identifiant et la dernière connexion ; ouverte au Bureau, elle lui montrerait ce qui ne sert qu'à la Direction → R2.

Dispositions : 1 accepté (R1, D4, A) ; 2 accepté (R2, D5, A). Scope Challenge : **scope accepted as-is**.

### 1. Architecture

**Deux formes** : (A, retenue) application `staff` qui crée l'absence de 002 à l'acceptation par `add_absence` ; (B) un état « en attente / acceptée » ajouté à `Absence` dans `interventions`, sans nouvelle application. B demande une migration dans `interventions` (interdite par le lot), mêle les congés des employés qui ne sont pas au planning aux absences du planning, et expose le statut à toutes les vues du planning. A cache derrière six fonctions (`request_leave`, `add_leave`, `accept`, `refuse`, `cancel`, `withdraw`) les verrous, les chevauchements, l'absence, le journal et la notification : interface plus petite pour plus de comportement.

**Drapeaux** : (2) fuite d'information — moments des demandes repris de `ABSENCE_PERIODS` (un seul propriétaire) ; (5) propriété partagée — `WorkerColor` écrit par `colors_for` et `choose_color`, tous deux dans `colors.py` sous le même verrou ; (6) deux façons — R1 ; (7) internes importables — `tests/test_boundaries.py` interdit `apps.staff` aux couches du dessous ; (8) liste tenue à la main — pages « Bientôt », routes et rubriques changées ensemble, test des pages « Bientôt » à jour. Aucun autre drapeau.

**Constats** :

1. [CRITICAL] (confidence: 9/10) `apps/interventions/availability.py:145` — `if not tracked or not all(work.precise for work in works):` : exiger le canton pour « Disponible » change le comportement de 002 dès la mise en ligne (plus de « Disponible » sur le dev partagé tant que la Direction n'a pas choisi le canton) et casse les tests de `tests/interventions/test_agenda.py` qui l'attendent. Règle de non-régression → R3.
2. [INFORMATIONAL] (confidence: 8/10) `apps/core/migration_safety.py:15` — `DESTRUCTIVE = (` : seules les opérations de cette liste sont refusées ; une opération sur mesure (comme la nouvelle `CreateRowsForEach`, ou une autre plus tard) passerait le contrôle sans examen → R4.
3. [INFORMATIONAL] (confidence: 7/10) `apps/interventions/absences.py:24` — `def describe(absence: Absence) -> str:` : le journal garde, pour chaque absence, l'intervenant, les dates, le moment et le motif ; la purge de conservation efface l'absence mais pas ces lignes (journal en ajout seul) → R5.

Échec réaliste par chemin nouveau : acceptation refusée par le planning (chevauchement) → message, demande en attente (test) ; migration sur une base où l'ancienne version crée un compte pendant le déploiement → fiche manquante lue comme vide (test) ; canton non choisi → avis au planning (test) ; purge en erreur → la sauvegarde passe quand même (`ExecStartPre=-`), erreur dans le journal du service.

Dispositions : 1 accepté (R3, D6, A) ; 2 accepté (R4, D7, A) ; 3 accepté (R5, D8, A).

### 2. Qualité du code

1. [INFORMATIONAL] (confidence: 9/10) `apps/interventions/photos.py:262` — `image.thumbnail((LONGEST_SIDE, LONGEST_SIDE), Image.Resampling.LANCZOS)` : la taille est aussi dans `image.draft(...)` ; le paramètre `longest_side` doit servir aux deux, avec la même garde des JPEG très allongés. Correction factuelle du plan, sans changement de comportement pour les photos d'intervention : notée, sans question.
2. [INFORMATIONAL] (confidence: 7/10) `apps/core/urls_soon.py:16` — `path("employes/", views.coming_soon_office, …)` : retirer `employes` et `conges` des pages « Bientôt » touche `SOON`, les routes et leurs tests ensemble ; `heures` reste. Noté dans les tâches (T009), sans question.

Réutilisation : aucune extraction de code commun proposée (aucun comportement dupliqué entre deux appelants existants) ; réutilisations directes listées au Step 0. Dispositions : 1 et 2 intégrés aux tâches, sans décision.

### 3. Tests

Cadre : pytest + pytest-django (PostgreSQL éphémère), Playwright pour les E2E (`pyproject.toml`, `tests/e2e/`).

```
CODE PATHS                                              USER FLOWS
[+] staff.holidays                                      [+] Demande → décision → planning
  ├── [GAP] Pâques 2026–2035, fériés de chaque canton     ├── [GAP] [→E2E] (browser) technicien demande, Direction accepte, absence au planning
  └── [GAP] Neuchâtel, Näfelser Fahrt, jours travaillés   ├── [GAP] refus avec motif, annulation, retrait
[+] staff.leave                                          └── [GAP] double envoi (chevauchement refusé)
  ├── [GAP] transitions et refus d'une demande décidée  [+] Droits
  ├── [GAP] acceptation refusée par le planning           ├── [GAP] technicien : 403 bureau, 404 objet d'un autre
  └── [GAP] deux décisions simultanées (deux transactions)└── [GAP] Bureau : 403 sur chaque envoi
[+] staff.balance                                        [+] Jours fermés au planning
  └── [GAP] demi-journées, fériés, fermetures, 2 années   ├── [GAP] mois, jour, semaine : « Fermé », jamais « Disponible »
[+] core.CreateRowsForEach + migration_safety            ├── [GAP] sans canton : avis, aucun « Disponible »
  ├── [GAP] une fiche par compte, rien d'autre changé     └── [GAP] alerte après « Planifier » un jour fermé
  └── [GAP] refus hors table neuve, opération inconnue  [+] Conservation
[+] interventions (agenda, availability) existants        ├── [GAP] aucune durée : rien d'effacé
  └── [★★★ TESTED] règles de 002 — tests/interventions/test_availability.py, test_agenda.py
                                                          └── [GAP] durée : effacé au-delà, journal, photos des désactivés

COVERAGE: 1/18 paths tested (6 %) | Code paths: 1/9 | User flows: 0/9
QUALITY: ★★★:1 | GAPS: 17 (1 E2E)
```

Exigences (chacune avec sa carte de valeur, toutes dans le périmètre approuvé, sans question nouvelle hormis R3) :

- `tests/staff/test_holidays.py` — Value: protects=dates des fériés et de Pâques 2026–2035 ; fails_when=une règle de date ou une liste cantonale change ; why_new=aucun test des jours fériés ; seam=none ; no_claim=listes des cantons autres que Genève non recoupées avec les lois cantonales.
- `tests/staff/test_balance.py` — Value: protects=solde avec demi-journées, fériés, fermetures, deux années ; fails_when=un jour fermé compte ou un Congé compte ; why_new=règle nouvelle ; seam=none ; no_claim=none beyond protects.
- `tests/staff/test_leave.py` — Value: protects=transitions, absence créée et retirée, demande décidée une fois ; fails_when=une décision passe deux fois ou l'absence manque ; why_new=règle nouvelle ; seam=none ; no_claim=notification (point d'appel vide jusqu'à F2).
- `tests/staff/test_rights.py` — Value: protects=403 et 404 pour technicien et Bureau sur chaque adresse du lot ; fails_when=une politique ou un contrôle d'objet saute ; why_new=adresses nouvelles ; seam=none ; no_claim=none beyond protects.
- `tests/interventions/test_closed_days.py` — Value: protects=« Fermé » jamais « Disponible », avis sans canton, alerte ; fails_when=le registre n'est plus lu ; why_new=comportement nouveau de 002 ; seam=none ; no_claim=registre réel inscrit par staff, pas un double.
- `tests/test_migration_safety.py` (ajouts) et `tests/staff/test_migration.py` — Value: protects=migration additive, une fiche par compte ; fails_when=l'opération écrit ailleurs ou est admise sur une table existante ; why_new=opération nouvelle ; seam=none ; no_claim=base réelle (base de test remplie de comptes fictifs).
- `tests/staff/test_purge.py` — Value: protects=rien effacé sans durée, effacement au-delà ; fails_when=la purge efface sans durée choisie ; why_new=règle nouvelle ; seam=none ; no_claim=minuterie systemd (commande appelée directement).
- `tests/e2e/test_leave.py` — Value: protects=parcours demande, acceptation, absence au planning, en moins d'une minute chacun ; fails_when=une page ou un lien du parcours casse ; why_new=aucun parcours de congé ; seam=none ; no_claim=notification (F2), lien dans Profil (après C2).
- Nombre de requêtes fixe pour `/employes/` et `/conges/` (`django_assert_num_queries`, N puis 2N employés) — Value: protects=pas de requête par employé ; fails_when=une lecture par ligne est ajoutée ; why_new=pages nouvelles ; seam=none ; no_claim=temps réel au serveur.

Tests rendus obsolètes : ceux de la liste de C1 sous `accounts:list` (`tests/accounts/test_account_management.py`, `tests/accounts/test_two_factor_reset.py`, `tests/core/test_section_tabs.py`) sont déplacés vers `/employes/`, pas supprimés. Artefact de plan de tests : voir « Test Plan Artifact » ci-dessous.

Dispositions : exigences intégrées aux tâches ; R3 (D6, A) fixe le contrat de non-régression.

### 4. Performance

1. [INFORMATIONAL] (confidence: 7/10) `apps/accounts/views_manage.py:56` — `away = absences.away(timezone.localdate())` : la liste de C1 lit les absences en une requête ; la liste de `staff` y ajoute congés, rendez-vous, jours fermés et photos : chacun en une lecture, jamais par ligne (une dizaine d'employés [estimated], mais la règle tient pour plus). Exigence de test ci-dessus ; pas de question.

Jours fériés calculés en mémoire (aucune requête) ; jours fermés : deux lectures par page (réglages, fermetures de la période). Dispositions : intégré aux tâches.

### Amendements de la revue (appliqués au plan)

- R1 : `apps/accounts/presence.py`, son inscription dans `apps/interventions/apps.py` et le calcul `presence()` de `views_manage.py` disparaissent ; `staff.presence` lit `absences.away_on` directement ; le gabarit `accounts/account_list.html` devient `staff/employee_list.html`.
- R2 : le Bureau voit les employés actifs seulement, sans identifiant, dernière connexion ni état de la double authentification ; la Direction voit tout, désactivés compris.
- R3 : contrat de non-régression de 002 (ledger) ; avis « choisissez le canton » au planning (jour et mois) ; ligne dans le compte rendu à JP.
- R4 : `migration_safety` refuse toute opération qui ne vient pas de Django, sauf `CreateRowsForEach` sur une table créée par la même migration.
- R5 : risque résiduel noté (D-186, modèle de menaces) : le journal garde les absences effacées par la conservation.
- R7 : `apps/interventions/closures.py` offre `use(reader)` (contexte) ; `tests/interventions/conftest.py` installe un lecteur neutre (`ClosedDays({}, True)`) pour les tests de 002 ; les tests planning + calendrier vivent dans `tests/staff/`.
- R8 : avis « jours fériés pas encore réglés » sur la semaine, le mois et le jour, avec le lien « Choisir le canton » pour la Direction ; une phrase dans le compte rendu et la note de relais.
- R9 : `absences.register_removal_guard(guard)` ; `staff` refuse le retrait au planning d'une absence liée à un congé accepté ; la vue « Absences » du planning affiche le message.
- R10 : un seul contrôle `employee_for(request, pk)` pour les pages d'un employé : 404 pour le Bureau sur un compte désactivé.
- R11, R12 : sous chaque solde, « calculé avec les jours fériés et fermetures actuels » ; avis si le canton manque.
- R13 : Genève testée contre les dates officielles 2026 et 2027 ; phrase d'aide sur la page des jours fériés (vérifier la liste, jours communaux et demi-journées en fermetures, pas de report d'un férié tombant un dimanche).
- R14 : `LeaveRequest.absence` en `SET_NULL`.
- R16 : le risque résiduel cite aussi les lignes `leave.*` du journal.
- R17 : hypothèse « tout compte est un employé » écrite dans la spec.
- R18 : `STAFF_LINKS` dans `tests/test_boundaries.py` : seuls les gabarits et vues listés d'`accounts` et de `core` nomment des routes de `staff`.

## Decision ledger

Toutes les réponses ci-dessous sont des décisions automatiques autorisées par la consigne du lot (session parente, 18.12.2026 : « prends les options recommandées et consigne-les ») ; elles restent « à valider au premier usage ».

### R1: Une seule façon de calculer l'état d'un employé
Finding: Step 0 n°1, INFORMATIONAL, confidence 9/10, `apps/accounts/views_manage.py:14`, relecteur natif
Plan baseline: proposition d'origine — liste déplacée dans `staff`, registre de C1 non mentionné
Runtime evidence: `apps/accounts/presence.py:16` (registre), `apps/interventions/apps.py:20` (inscription), `apps/accounts/views_manage.py:56` (seul lecteur)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R1 registre et calcul de C1 | non mentionnés (pending) | supprimés ; `staff.presence` seul, tests déplacés | gardés à côté de `staff.presence` |
Question D4:
D4 — État des employés : une seule source ? Project: Fildeau, lot F4. ELI10 : la page de C1 savait déjà dire « En congé » ou « Absent » par un registre ; la nouvelle page le dira aussi, avec plus de cas. Garder les deux, c'est deux réponses possibles à la même question. Stakes : un agent qui modifie l'une ne voit pas l'autre. Recommendation: A because une seule source évite qu'une page dise « En poste » et l'autre « En congé ». Pros / cons: A ✅ un seul calcul, un registre de moins ❌ tests de C1 à déplacer ; B ✅ rien à déplacer ❌ deux vérités. Net: A. Completeness: A 10/10, B 6/10.
Header: État des employés
Options:
A) Une seule source (recommended)
Supprimer le registre `apps.accounts.presence`, son inscription et le calcul de C1 ; `staff.presence` lit le planning ; effort CC ~10 min ; risque faible ; moins à maintenir.
B) Garder les deux
Laisser le registre et le calcul de C1 inutilisés ou en double ; aucun effort ; deux sources à tenir d'accord.
State: approved
Actual answer: A) Une seule source — décision automatique autorisée (18.12.2026)
Accepted scope: suppression du registre, de son inscription et de `presence()` ; tests déplacés vers `staff`
History: none

### R2: Ce que le Bureau voit dans « Employés »
Finding: Step 0 n°2, INFORMATIONAL, confidence 8/10, `apps/accounts/templates/accounts/account_list.html`, relecteur natif
Plan baseline: proposition d'origine — Bureau en lecture, contenu non précisé
Runtime evidence: la liste de C1 n'est ouverte qu'à la Direction (`apps/accounts/urls.py:26`, politique direction) et montre identifiant et dernière connexion
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R2 contenu pour le Bureau | non précisé (pending) | employés actifs, sans identifiant, connexion ni double authentification | tout, comme la Direction |
Question D5:
D5 — Que voit le Bureau ? Project: Fildeau, lot F4. ELI10 : le Bureau consulte les fiches ; l'identifiant de connexion et la date de dernière connexion ne lui servent à rien et aident un attaquant. Stakes : moindre exposition des comptes. Recommendation: A because il voit ce qui sert à son travail, rien d'autre (minimisation). Pros / cons: A ✅ moins d'informations de comptes exposées ❌ deux versions du gabarit ; B ✅ un seul gabarit ❌ identifiants montrés sans besoin. Net: A. Completeness: A 10/10, B 7/10.
Header: Vue du Bureau
Options:
A) Vue réduite (recommended)
Employés actifs seulement, nom, fonction, état ; ni identifiant, ni dernière connexion, ni double authentification ; effort CC ~5 min ; tests négatifs.
B) Même vue que la Direction
Tout afficher au Bureau ; aucun effort ; informations de comptes visibles sans besoin.
State: approved
Actual answer: A) Vue réduite — décision automatique autorisée (18.12.2026)
Accepted scope: gabarit conditionné au rôle ; désactivés et informations de compte pour la Direction seule ; test du Bureau
History: étendu par R10 (18.12.2026) : 404 pour le Bureau sur les pages d'un employé désactivé.

### R3: Contrat de non-régression du planning (002)
Finding: Architecture n°1, CRITICAL, confidence 9/10, `apps/interventions/availability.py:145`, relecteur natif
Plan baseline: proposition d'origine — « Disponible » exige aussi le canton (D-185)
Runtime evidence: `tests/interventions/test_agenda.py` attend « Disponible » ; sans canton, le registre rendra `known=False`
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R3 « Disponible » sans canton | absent du contrat (pending) | jamais, avec avis ; règles de 002 inchangées une fois le canton choisi ; tests existants avec un canton | comme avant (aucun férié connu = aucun) |
Question D6:
D6 — Contrat de non-régression du planning. Project: Fildeau, lot F4. ELI10 : aujourd'hui le planning dit « Disponible » quand les horaires sont saisis et les absences tenues ; avec les jours fériés, il ne peut le dire honnêtement que s'il connaît le canton. Stakes : après la mise en ligne, plus personne n'est « Disponible » tant que la Direction n'a pas choisi le canton. Recommendation: A because D-077 interdit un « Disponible » non sûr, et un férié ne doit jamais l'être ; l'avis et le compte rendu à JP rendent le changement visible. Pros / cons: A ✅ jamais faux ❌ un réglage de plus à faire au début ; B ✅ rien ne change à la mise en ligne ❌ « Disponible » un jour férié tant que le canton manque. Net: A. Completeness: A 10/10, B 5/10.
Header: Disponible sans canton
Options:
A) Avis, jamais faux (recommended)
Préserver toutes les règles de 002 quand le canton est choisi ; changement voulu : sans canton, aucun « Disponible » et un avis (jour, mois) qui dit que la Direction choisit le canton dans Paramètres ; jours fermés « Fermé · nom » ; tests existants complétés d'un canton, tests nouveaux pour l'avis ; ligne dans le compte rendu à JP ; effort CC ~20 min.
B) Comme avant
Sans canton, le planning ignore les jours fériés et peut dire « Disponible » un jour férié ; aucun test changé.
State: approved
Actual answer: A) Avis, jamais faux — décision automatique autorisée (18.12.2026)
Accepted scope: contrat ci-dessus ; assertions : (1) canton choisi, jour ouvert sans absence ni rendez-vous → « Disponible » et plages comme 002 ; (2) jour férié observé ou fermeture → « Fermé · nom », jamais « Disponible » (jour, mois, semaine) ; (3) sans canton → aucun « Disponible », avis
History: R7 (18.12.2026) remplace « tests existants complétés d'un canton » par un lecteur neutre pour les tests de 002 (aucune assertion de 002 modifiée) ; R8 (18.12.2026) étend l'avis à la semaine et ajoute le lien « Choisir le canton ».

### R4: Opérations de migration inconnues
Finding: Architecture n°2, INFORMATIONAL, confidence 8/10, `apps/core/migration_safety.py:15`, relecteur natif
Plan baseline: proposition d'origine — le contrôle reconnaît `CreateRowsForEach` seulement
Runtime evidence: `migration_problems` n'examine que `DESTRUCTIVE`, `AddField`, `AlterField` (`apps/core/migration_safety.py:81`)
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R4 opération hors de Django | admise sans examen | refusée, sauf `CreateRowsForEach` sur une table neuve | admise (seule la nouvelle est examinée) |
Question D7:
D7 — Opérations de migration sur mesure. Project: Fildeau, lot F4. ELI10 : le contrôle bloque les opérations dangereuses qu'il connaît ; une opération écrite dans le projet lui échappe. Ce lot en ajoute une ; d'autres pourraient suivre. Stakes : une réécriture de données réelles qui passe le contrôle. Recommendation: A because fermer la porte que ce lot ouvre coûte une condition et un test. Pros / cons: A ✅ toute opération du projet doit être reconnue ❌ une opération future demandera une règle ; B ✅ rien de plus ❌ une opération inconnue passe. Net: A. Completeness: A 10/10, B 7/10.
Header: Opérations inconnues
Options:
A) Refuser l'inconnu (recommended)
Toute opération dont la classe ne vient pas de Django est refusée, sauf `CreateRowsForEach` sur une table créée par la même migration ; tests (admise, refusée hors table neuve, inconnue refusée) ; effort CC ~10 min.
B) Seulement la nouvelle
Reconnaître `CreateRowsForEach` et laisser passer toute autre opération du projet.
State: approved
Actual answer: A) Refuser l'inconnu — décision automatique autorisée (18.12.2026)
Accepted scope: règle et trois tests dans `tests/test_migration_safety.py`
History: none

### R5: Absences effacées et journal
Finding: Architecture n°3, INFORMATIONAL, confidence 7/10, `apps/interventions/absences.py:24`, relecteur natif
Plan baseline: proposition d'origine — la purge efface absences, demandes et droits
Runtime evidence: `describe()` écrit intervenant, dates, moment et motif au journal (`apps/interventions/absences.py:24`) ; le journal n'est jamais modifié
Comparison grid:
| Choix | Actuel | A | B |
|---|---|---|---|
| R5 lignes du journal des absences effacées | gardées, non dit | gardées, risque résiduel écrit (D-186, modèle de menaces) | rendues anonymes par la purge |
Question D8:
D8 — Journal et conservation. Project: Fildeau, lot F4. ELI10 : quand la purge efface une vieille absence, le journal garde une ligne qui dit qui était absent et quand. Le journal ne se modifie jamais : c'est ce qui le rend digne de confiance. Stakes : une donnée personnelle gardée plus longtemps que la durée choisie. Recommendation: A because le journal a sa propre règle de conservation et toucher au journal affaiblit la preuve ; le dire suffit pour que le client tranche. Note: options differ in kind, not coverage — no completeness score.
Header: Journal et purge
Options:
A) Écrire le risque (recommended)
Garder le journal intact ; noter le risque résiduel dans D-186 et le modèle de menaces ; la durée du journal reste une décision du client ; effort CC ~5 min.
B) Anonymiser
La purge réécrit les lignes du journal des absences effacées ; casse la règle « journal jamais modifié ».
State: approved
Actual answer: A) Écrire le risque — décision automatique autorisée (18.12.2026)
Accepted scope: phrase dans D-186 (déjà présente), entrée dans `docs/security/threat-model.md`
History: étendu par R16 (18.12.2026) aux lignes `leave.*` du journal.

### Outside voice

Running the outside voice automatically (standard step). Disable: `gstack-config set codex_reviews disabled`. Préflight : `CODEX_MODE: not_installed` (CLI codex absente) → relecteur natif de secours (sous-agent Plan, en arrière-plan, minuterie de cinq minutes) ; rapport complet reçu en 233 s, avant la minuterie (arrêtée). Couverture : native seulement, pas de couverture extérieure revendiquée.

OUTSIDE VOICE (Claude subagent):

> 1. **High** — le remplissage par migration est redondant : la lecture tolérante d'une fiche manquante (FR-001) suffit ; `CreateRowsForEach`, le changement de `migration_safety` (R4), le test de migration et le signal pourraient disparaître ; US1-1 est une décision de l'agent.
> 2. **Medium** — le contrat de non-régression de 002 n'a pas de mécanisme de test : le lecteur des jours fermés est inscrit pour toute la suite ; un canton par défaut mettrait de vrais fériés dans les dates des tests de 002 ; proposition : lecteur neutre `ClosedDays({}, True)` pour les tests de 002 et tests d'intégration séparés.
> 3. **Medium** — avec la mise en ligne automatique, le planning perd « Disponible » dès la première minute ; traiter un canton absent comme « aucun férié » avec un avis, ou obtenir l'accord de JP avant la fusion automatique ; une ligne dans le compte rendu ne suffit pas.
> 4. **Medium** — congé et absence du planning deviennent deux sources : `remove_absence` peut retirer l'absence liée, la demande reste acceptée (solde, « En congé ») ; bloquer ou rediriger ce retrait, ou dériver l'état de l'absence vivante.
> 5. **Medium** — R2 ne couvre que la liste : fiche, congés, absences et photo d'un employé désactivé restent ouverts au Bureau par l'identifiant ; « Bureau : actifs seulement, sinon 404 » dans le contrat et les tests négatifs.
> 6. **Medium** — les soldes changent après coup (jours travaillés valables chaque année, canton changé, fermeture ajoutée) ; stocker les jours comptés à l'acceptation ou dater les réglages ; au moins un avis « jours fériés inconnus » sur les soldes.
> 7. **Medium** — le catalogue des 26 cantons n'est pas vérifiable (tests contre la même table ; différences communales et demi-journées non représentées) ; n'offrir que les cantons vérifiés.
> 8. **Low** — ordre de la purge (PROTECT : demandes avant absences), échec de la purge sans alerte, et journal `leave.*` gardé sans limite (R5 ne couvre que les absences).
> 9. **Low** — compte = employé n'est pas dit : comptes de service compris ; employés sans compte impossibles.
> 10. **Low** — dépendances d'URL vers `staff` depuis `accounts` invisibles au test des frontières ; schéma de la ligne 48 périmé (R1).
>
> Recommendation: revise the plan before tasks because dropping the redundant backfill (1) leaves the shared migration-safety gate untouched, and the 002 test strategy (2), the auto-deploy gap (3) and the leave/absence ownership (4) need decisions before implementation starts.
>
> VERDICT: FINDINGS

(Rapport du relecteur résumé fidèlement, constat par constat, dans l'ordre et avec ses sévérités ; sa recommandation et son verdict sont cités tels quels.)

**Vérification faite pendant la tension (constat 7)** : sources officielles lues le 18.12.2026 — loi genevoise sur les jours fériés (rsGE J 1 45, art. 1 al. 1 : 1er janvier, Vendredi saint, lundi de Pâques, Ascension, lundi de Pentecôte, 1er août, Jeûne genevois, Noël, 31 décembre ; Jeûne : jeudi qui suit le premier dimanche de septembre) et page « Jours fériés officiels » du canton (dates 2026 et 2027, identiques au calcul de l'agent). Le report au lendemain d'un férié tombant un dimanche est, selon l'art. 1 al. 2, réservé aux entreprises non soumises à la loi fédérale sur le travail : non appliqué par défaut (une fermeture l'ajoute).

**Cross-model tension** (décisions R6 à R18 ci-dessous, menus à quatre options) :

| Constat | Décision | Réponse |
|---|---|---|
| 1 remplissage redondant | R6 | B) Keep — demandé par la consigne du lot (« une migration de données additive crée une fiche pour chaque compte existant ») ; R4 ferme un trou qui existe sans ce lot |
| 2 mécanisme des tests de 002 | R7 | A) Apply |
| 3 « Disponible » perdu à la mise en ligne | R8 | B) Keep, avis sur les trois vues du planning |
| 4 deux sources congé / absence | R9 | A) Apply (retrait refusé au planning) |
| 5 Bureau et employés désactivés | R10 | A) Apply |
| 6a avis sur les soldes sans canton | R11 | A) Apply |
| 6b jours comptés figés | R12 | B) Keep (calcul selon les réglages actuels, dit à l'écran) |
| 7 26 cantons | R13 | B) Keep, Genève vérifiée aux sources officielles, liste montrée à la Direction avec une phrase d'aide |
| 8a ordre de la purge | R14 | A) Apply (`SET_NULL` sur l'absence liée) |
| 8b échec de la purge sans alerte | R15 | B) Keep (comportement existant de toutes les purges ; suite au backlog pour l'exploitation, R21) |
| 8c journal des congés | R16 | A) Apply (risque résiduel étendu aux lignes `leave.*`) |
| 9 compte = employé | R17 | A) Apply (hypothèse écrite dans la spec) |
| 10a noms de routes de `staff` dans `accounts` | R18 | A) Apply (liste fermée et test, comme les boutons d'export) |
| 10b schéma périmé | — | correction factuelle, faite sans question |

### Décisions de la tension (R6 à R18)

Format commun : Finding (constat du relecteur, sévérité, source) ; Plan baseline ; Runtime evidence ; grille ; question avec le menu à quatre options (A Apply / B Keep current / C Investigate / D Defer) ; réponse automatique autorisée (consigne du lot, 18.12.2026) ; périmètre accepté.

### R6: Remplissage des fiches par la migration
Finding: outside n°1, High, relecteur natif de secours ; Plan baseline: `CreateRowsForEach` + R4 ; Runtime evidence: consigne du lot, section « Contenu », point 3 (migration de données additive demandée)
Comparison grid: | R6 remplissage | Actuel : migration de données | A : aucune (fiche créée à la première modification) | B : migration de données gardée | C : enquête | D : reporté |
Question D9: D9 — Garder la migration de données ? ELI10 : les fiches peuvent naître à la première modification, mais la consigne du lot demande qu'elles existent dès la migration. Recommendation: B because la consigne l'exige et R4 renforce le contrôle partagé au lieu de l'affaiblir. Pros / cons: A ✅ contrôle des migrations inchangé ❌ consigne non tenue ; B ✅ consigne tenue, fiches visibles d'emblée ❌ une opération et une règle de plus. Net: B. Completeness: A 7/10, B 10/10.
Header: Fiches à la migration
Options: A) Apply this change — supprimer le remplissage ; B) Keep this row's current value (recommended) — migration de données par `CreateRowsForEach` ; C) Investigate before choosing — demander à la session parente ; D) Defer this proposed change only — garder sans décider.
State: approved — Actual answer: B) Keep — Accepted scope: inchangé (plan et R4)

### R7: Mécanisme des tests de non-régression de 002
Finding: outside n°2, Medium ; Plan baseline: R3 (contrat) sans mécanisme ; Runtime evidence: `StaffConfig.ready()` inscrit le lecteur pour toute la suite (plan, « Couches et registre »)
Comparison grid: | R7 tests de 002 | Actuel : non dit | A : lecteur neutre `ClosedDays({}, True)` pour `tests/interventions/`, intégration dans `tests/staff/` | B : canton par défaut dans les tests de 002 | C | D |
Question D10: D10 — Comment prouver que 002 ne change pas ? Recommendation: A because les tests de 002 restent tels quels et prouvent ses règles ; les tests de `staff` prouvent le calendrier. Completeness: A 10/10, B 6/10.
Header: Tests de 002
Options: A) Apply this change (recommended) — fixture automatique dans `tests/interventions/conftest.py` qui remplace le lecteur par un lecteur neutre, désactivable ; tests d'intégration planning + calendrier dans `tests/staff/` ; B) Keep this row's current value — canton choisi dans les tests de 002 ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: fixture neutre (contexte `closures.use()`), tests d'intégration séparés, aucune assertion de 002 modifiée

### R8: « Disponible » à la mise en ligne automatique
Finding: outside n°3, Medium ; Plan baseline: R3 (A) ; Runtime evidence: D-078 (mise en ligne sans personne), la page du canton n'existe qu'après le déploiement
Comparison grid: | R8 canton absent | Actuel (R3) : aucun « Disponible », avis jour et mois | A : aucun férié connu, « Disponible » comme avant, avis | B : R3 gardé, avis sur les trois vues avec lien pour la Direction | C | D |
Question D11: D11 — Que faire tant que le canton manque ? ELI10 : sans canton, le planning ne sait pas quels jours sont fériés ; il peut se taire (B) ou risquer « Disponible » un jour férié (A). JP est injoignable : son accord avant la fusion n'est pas possible, la consigne du lot dit d'avancer. Stakes : réversible en une minute (choisir Genève), aucune donnée perdue. Recommendation: B because D-077 interdit un « Disponible » non sûr et l'avis, sur chaque vue, dit à la Direction quoi faire. Completeness: A 6/10, B 10/10.
Header: Canton absent
Options: A) Apply this change — canton absent = aucun férié, avis ; B) Keep this row's current value (recommended) — aucun « Disponible », avis sur semaine, mois et jour, lien « Choisir le canton » pour la Direction, phrase dans le compte rendu et la note de relais ; C) Investigate — demander à la session parente avant la fusion ; D) Defer.
State: approved — Actual answer: B) Keep — Accepted scope: avis sur les trois vues, lien pour la Direction, ligne du compte rendu

### R9: Retrait au planning d'une absence venue d'un congé
Finding: outside n°4, Medium ; Plan baseline: congé accepté reste accepté si l'absence est retirée au planning ; Runtime evidence: `remove_absence` (`apps/interventions/absences.py:148`) ne connaît pas les congés
Comparison grid: | R9 retrait au planning | Actuel : permis, congé inchangé | A : refusé avec un message vers « Congés / Vacances » (crochet de garde inscrit par `staff`) | B : permis | C | D |
Question D12: D12 — Une seule source pour un congé accepté ? Recommendation: A because retirer un congé est une décision de la Direction ; le Bureau ne doit pas la défaire au planning, et l'absence suit toujours le congé. Completeness: A 10/10, B 5/10.
Header: Absence d'un congé
Options: A) Apply this change (recommended) — registre de gardes dans `apps.interventions.absences` (`register_removal_guard`), `staff` refuse le retrait d'une absence liée à un congé accepté (« Retirez ce congé dans Congés / Vacances ») ; la vue du planning montre le message ; tests ; B) Keep ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: garde, message, tests (Bureau et Direction)

### R10: Employés désactivés et Bureau
Finding: outside n°5, Medium ; Plan baseline: R2 sur la liste seulement ; Runtime evidence: `contracts/routes.md` (politique office sur fiche, congés, absences, photo)
Comparison grid: | R10 pages d'un désactivé pour le Bureau | Actuel : ouvertes | A : 404 | B : ouvertes | C | D |
Question D13: D13 — Le Bureau voit-il les désactivés par leur adresse ? Recommendation: A because R2 ne vaut que s'il vaut partout. Completeness: A 10/10, B 6/10.
Header: Désactivés et Bureau
Options: A) Apply this change (recommended) — 404 pour le Bureau sur fiche, congés, absences et photo d'un compte désactivé ; tests ; B) Keep ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: contrôle commun `employee_for(request, pk)` et tests

### R11: Avis sur les soldes sans canton
Finding: outside n°6 (première partie), Medium ; Plan baseline: aucun avis ; Runtime evidence: `ClosedDays.known` (plan, registre)
Comparison grid: | R11 avis | Actuel : aucun | A : avis « jours fériés pas encore réglés » sur chaque solde | B : aucun | C | D |
Question D14: D14 — Dire qu'un solde compte peut-être des jours fériés ? Recommendation: A because un solde faux sans le dire est pire qu'un solde provisoire signalé. Completeness: A 10/10, B 5/10.
Header: Avis des soldes
Options: A) Apply this change (recommended) ; B) Keep ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: avis sur fiche, « Congés / Vacances » et « Mes congés »

### R12: Jours comptés figés à l'acceptation
Finding: outside n°6 (seconde partie), Medium ; Plan baseline: solde calculé à la lecture (research.md R7) ; Runtime evidence: D-100 (« ils ne comptent pas dans les congés pris » : une fermeture ajoutée ensuite rend les jours)
Comparison grid: | R12 jours pris | Actuel : calculés selon les réglages actuels | A : figés à l'acceptation (par année) | B : calculés, règle dite à l'écran | C | D |
Question D15: D15 — Figer les jours pris ? ELI10 : figer protège les années passées d'un changement de réglage, mais une fermeture décidée après une acceptation ne rendrait plus les jours, contrairement à D-100. Recommendation: B because D-100 veut que fériés et fermetures ne comptent jamais, et les réglages changent rarement (canton une fois, jours travaillés une fois). Note: options differ in kind, not coverage — no completeness score.
Header: Jours pris
Options: A) Apply this change — stocker les jours comptés par année à l'acceptation ; B) Keep this row's current value (recommended) — calcul à la lecture, phrase « calculé avec les jours fériés et fermetures actuels » sous chaque solde ; C) Investigate ; D) Defer.
State: approved — Actual answer: B) Keep — Accepted scope: phrase sous les soldes

### R13: Les 26 cantons
Finding: outside n°7, Medium ; Plan baseline: 26 cantons d'après Wikipédia ; Runtime evidence: Genève vérifiée le 18.12.2026 (loi rsGE J 1 45 art. 1 ; page officielle du canton, dates 2026 et 2027)
Comparison grid: | R13 cantons offerts | Actuel : 26, source Wikipédia | A : seulement les cantons vérifiés (Genève) | B : 26 ; Genève vérifiée et testée contre les dates officielles ; liste montrée à la Direction avant usage, phrase d'aide (vérifier, décocher, ajouter une fermeture ; jours communaux et demi-journées en fermetures ; pas de report du dimanche) | C | D |
Question D16: D16 — Offrir 26 cantons ? ELI10 : l'entreprise est dans un seul canton ; les autres listes ne sont pas recoupées avec leurs lois. Une erreur ne serait pas muette : la Direction voit les dates du canton choisi avant de s'en servir. Recommendation: B because D-100 promet le choix du canton, la liste choisie est toujours montrée avec ses dates, et Genève, le cas réel, est prouvée contre les sources officielles. Pros / cons: A ✅ rien de non vérifié ❌ un choix promis par D-100 retiré ; B ✅ choix tenu, erreurs visibles et corrigeables ❌ listes hors Genève de seconde main. Net: B. Completeness: A 7/10, B 10/10.
Header: Cantons offerts
Options: A) Apply this change ; B) Keep this row's current value (recommended) ; C) Investigate — lire les lois des 25 autres cantons ; D) Defer.
State: approved — Actual answer: B) Keep — Accepted scope: tests de Genève contre les dates officielles 2026 et 2027, phrase d'aide, provenance dans research.md

### R14: Ordre de la purge
Finding: outside n°8a, Low ; Plan baseline: `LeaveRequest.absence` en `PROTECT` ; Runtime evidence: la purge efface les demandes avant les absences (research.md R6)
Comparison grid: | R14 lien vers l'absence | Actuel : PROTECT | A : SET_NULL (une absence effacée laisse la demande sans lien) | B : PROTECT | C | D |
Question D17: D17 — Rendre la purge insensible à l'ordre ? Recommendation: A because une purge qui échoue chaque nuit ne se voit pas (R15). Completeness: A 10/10, B 7/10.
Header: Lien de l'absence
Options: A) Apply this change (recommended) ; B) Keep ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: `on_delete=SET_NULL`, test de purge dans les deux ordres

### R15: Échec de la purge sans alerte
Finding: outside n°8b, Low ; Plan baseline: rien ; Runtime evidence: `ExecStartPre=-` (`deploy/systemd/fildeau-backup.service:15`) ignore l'échec pour toutes les purges, avant ce lot
Comparison grid: | R15 alerte | Actuel : aucune | A : alerte dans ce lot | B : aucune dans ce lot (suite tenue au backlog, R21) | C | D : décision laissée ouverte |
Question D18: D18 — Alerter si la purge échoue ? Recommendation: B because le comportement est commun à toutes les purges et relève de la surveillance (T3), hors de ce lot ; la suite est tenue au backlog (R21). Note: options differ in kind, not coverage — no completeness score.
Header: Alerte de purge
Options: A) Apply this change ; B) Keep this row's current value (recommended) ; C) Investigate ; D) Defer this proposed change only.
State: approved — Actual answer: B) Keep — Accepted scope: aucune alerte dans ce lot ; suite au backlog (R21)
History: D) Defer → B) Keep + R21, 18.12.2026 (avant la fin de la revue) : « Defer » laisse la ligne ouverte, alors que la décision prise est « pas dans ce lot, suite tenue au backlog » ; même périmètre.

### R16: Journal des congés
Finding: outside n°8c, Low ; Plan baseline: R5 (absences) ; Runtime evidence: journal `leave.*` (data-model.md, transitions)
Comparison grid: | R16 risque résiduel | Actuel : absences seulement | A : absences et congés | B : absences | C | D |
Question D19: D19 — Étendre le risque résiduel au journal des congés ? Recommendation: A because la même règle s'applique aux deux. Completeness: A 10/10, B 6/10.
Header: Journal des congés
Options: A) Apply this change (recommended) ; B) Keep ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: D-186 et modèle de menaces citent `leave.*`

### R17: Compte = employé
Finding: outside n°9, Low ; Plan baseline: implicite ; Runtime evidence: chaque compte a un rôle (`apps/accounts/models.py`), la liste de C1 montrait déjà tous les comptes
Comparison grid: | R17 hypothèse | Actuel : non dite | A : écrite (tout compte est un employé ; un compte de service se désactive) | B : non dite | C | D |
Question D20: D20 — Écrire l'hypothèse ? Recommendation: A because elle conditionne la purge des photos et les listes. Completeness: A 10/10, B 6/10.
Header: Compte et employé
Options: A) Apply this change (recommended) ; B) Keep ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: phrase dans `spec.md` (Assumptions)

### R18: Routes de `staff` nommées par `accounts`
Finding: outside n°10a, Low ; Plan baseline: liens de « Compte et accès » vers la fiche, création vers la fiche, `/comptes/` vers `/employes/` ; Runtime evidence: `tests/test_boundaries.py` ne lit que les imports (sauf `EXPORT_BUTTONS`)
Comparison grid: | R18 noms de routes | Actuel : libres | A : liste fermée (`STAFF_LINKS`) et test, comme les boutons d'export | B : libres | C | D |
Question D21: D21 — Encadrer ces noms de routes ? Recommendation: A because un test qui liste les seuls endroits permis rend la dépendance visible et la borne. Completeness: A 10/10, B 6/10.
Header: Routes de staff
Options: A) Apply this change (recommended) ; B) Keep ; C) Investigate ; D) Defer.
State: approved — Actual answer: A) Apply — Accepted scope: `STAFF_LINKS` et test dans `tests/test_boundaries.py`

### Suites possibles (TODO, R19 à R22)

Le dépôt n'a pas de `TODOS.md` : les suites vont au backlog (`docs/plans/backlog.md`) et au suivi (`docs/plans/current.md`), où Spec Kit et le projet les tiennent (AGENTS.md). Options de chaque suite : A) l'ajouter au backlog ; B) ne pas la garder ; C) la faire dans cette PR.

### R19: Lien « Mes congés » dans Profil
What: ajouter le lien « Mes congés » dans Profil (téléphone et bureau). Why: vues et tests prêts ; sans lien, il faut connaître l'adresse. Pros: parcours complet au téléphone. Cons: Profil change aussi dans C2 (conflit si fait avant sa fusion). Context: consigne de la session parente : lien seulement après la fusion de C2 (« je te préviens ») ; vues `staff:my_leave*` prêtes et testées. Effort: S. Priority: P1. Depends on: fusion de C2 (look du téléphone).
Question D22: D22 — Lien Profil après C2 ? Recommendation: A because la consigne lie ce lien à la fusion de C2 ; il se fait dans ce lot si la session parente annonce cette fusion avant la PR. Note: options differ in kind, not coverage — no completeness score.
Header: Lien Profil
State: approved — Actual answer: A) Ajouter au backlog (fait dans ce lot si C2 fusionne avant la PR) — décision automatique autorisée (18.12.2026)
Accepted scope: ligne F4 du backlog et de `current.md` : « reste : lien Profil après C2 »

### R20: Durée du journal pour les absences et les congés
What: décider avec le client une durée de conservation du journal (ou l'anonymisation des lignes `absence.*` et `leave.*` anciennes). Why: risque résiduel R5 et R16. Pros: conservation tenue jusque dans le journal. Cons: toucher au journal affaiblit la preuve ; décision du client. Context: D-186, modèle de menaces. Effort: M. Priority: P3. Depends on: décision du client.
Question D23: D23 — Garder cette suite ? Recommendation: A because la décision appartient au client et doit rester visible. Note: options differ in kind, not coverage — no completeness score.
Header: Durée du journal
State: approved — Actual answer: A) Ajouter au backlog — décision automatique autorisée (18.12.2026)
Accepted scope: une ligne au backlog (décisions à prendre avec le client)

### R21: Alerte si la purge de la nuit échoue
What: signaler un échec de `purge_expired` (aujourd'hui seulement dans le journal du service). Why: R15 ; une purge en échec chaque nuit laisse les données s'accumuler. Pros: conservation tenue. Cons: travail de surveillance, hors lot. Context: `deploy/systemd/fildeau-backup.service:15` (`ExecStartPre=-`). Effort: S. Priority: P2. Depends on: lot T3 (« Surveillance et maintenance »).
Question D24: D24 — Garder cette suite ? Recommendation: A because elle complète T3 et rend la conservation vérifiable. Note: options differ in kind, not coverage — no completeness score.
Header: Alerte de purge
State: approved — Actual answer: A) Ajouter au backlog (lot T3) — décision automatique autorisée (18.12.2026)
Accepted scope: une ligne dans T3 du backlog

### R22: Recouper les listes des autres cantons
What: vérifier les listes des 25 cantons autres que Genève dans leurs lois. Why: R13 (listes de seconde main). Pros: listes sûres pour une entreprise d'un autre canton. Cons: 25 lois à lire pour un client genevois ; la liste choisie est toujours montrée avec ses dates. Effort: M. Priority: P4. Depends on: un usage hors de Genève.
Question D25: D25 — Garder cette suite ? Recommendation: B because l'entreprise est à Genève, vérifiée ; la phrase d'aide et la liste datée couvrent les autres cas. Note: options differ in kind, not coverage — no completeness score.
Header: Autres cantons
State: approved — Actual answer: B) Ne pas la garder — décision automatique autorisée (18.12.2026)
Accepted scope: aucun (provenance déjà dite dans research.md)

Approval readiness: PASS — R1 à R4 (D4 à D7, A), R5 (D8, A), R6 (D9, B), R7 (D10, A), R8 (D11, B), R9 (D12, A), R10 (D13, A), R11 (D14, A), R12 (D15, B), R13 (D16, B), R14 (D17, A), R15 (D18, B), R16 (D19, A), R17 (D20, A), R18 (D21, A), R19 (D22, A), R20 (D23, A), R21 (D24, A), R22 (D25, B) ; sélecteurs D1 (B), D2 (A), D3 (A) ; toutes des décisions automatiques autorisées par la consigne du lot (18.12.2026). Contrat de non-régression de 002 : R3, mécanisme R7.

## Revue : sorties

### NOT in scope
- Onglet « Documents » de la fiche : pièces d'employé (contrats, certificats) demandent leurs propres règles de conservation et d'accès ; hors lot (spec, Assumptions).
- Notifications (F2) : seul le point d'appel `notify_leave_decision` existe, sans effet.
- Heures (F6) : la tuile mène à une page « Bientôt ».
- Lien « Mes congés » dans Profil : après la fusion de C2 (R19).
- Alerte sur l'échec de la purge : lot T3 (R21).
- Durée du journal : décision du client (R20).
- Listes des autres cantons recoupées avec leurs lois : non gardé (R22).
- Jours fériés communaux et demi-journées : saisis en fermetures, pas calculés (R13).

### What already exists
Voir Step 0 (tableau des réutilisations). Ajouts de la tension : la garde de retrait (R9) reprend la forme du registre `closures.register` (une fonction inscrite par `staff`, aucune importation vers le haut) ; `STAFF_LINKS` (R18) reprend le test des boutons d'export (`tests/test_boundaries.py`) ; le lecteur neutre des tests (R7) remplace le registre le temps d'un test, comme les réglages de pytest-django. Aucune extraction de code commun.

### Diagrams
```
Demande (technicien)  ──request_leave──►  pending ──cancel (employé)──► cancelled
                                              │
                         refuse (Direction) ◄─┤
                                              ▼ accept (Direction, ligne verrouillée)
                                 interventions.absences.add_absence(..., reason=conge)
                                    │ refusé (chevauchement)      │ créé
                                    ▼                             ▼
                          reste pending + message          accepted ── withdraw ──► withdrawn
                                                                │       (remove_absence)
                         planning:absence_remove ──► garde staff : refus « Congés / Vacances » (R9)

Purge de la nuit (purge_expired → StaffConfig.purge_expired, si durée choisie)
  demandes finies avant la limite ─► absences finies avant la limite ─► droits des années closes
  ─► photos des comptes désactivés ─► journal : nombres seulement      (ordre indifférent : SET_NULL, R14)

Planning (mois, semaine, jour) ── closures.closed_days(début, fin) ──► lecteur staff (canton, jours travaillés, fermetures)
     known=False (sans canton) ─► aucun « Disponible » + avis (R3, R8)     jour fermé ─► « Fermé · nom »
```
Diagrammes en commentaire dans le code : `apps/staff/leave.py` (états d'une demande), `apps/interventions/closures.py` (registre et contrat `known`).

### Failure modes
| Chemin | Échec réaliste | Test | Traitement | Visible |
|---|---|---|---|---|
| Acceptation | le planning refuse l'absence (chevauchement) | `tests/staff/test_leave.py` | demande en attente, message du planning | oui |
| Acceptation | deux décisions simultanées | `tests/staff/test_leave.py` (deux transactions) | ligne verrouillée, « déjà décidée » | oui |
| Retrait au planning | absence d'un congé accepté | `tests/staff/test_leave.py` | garde, message (R9) | oui |
| Planning | canton non choisi | `tests/interventions/test_closed_days.py` | aucun « Disponible », avis | oui |
| Migration | compte créé par l'ancienne version pendant le déploiement | `tests/staff/test_employee.py` | fiche lue vide, créée à la première modification | sans objet |
| Purge | erreur pendant la purge | `tests/staff/test_purge.py` (ordre, sans durée) | sauvegarde maintenue (`ExecStartPre=-`), erreur au journal du service | journal du service (alerte : R21) |
| Photo | fichier refusé ou trop grand | `tests/staff/test_photo.py` | message du formulaire | oui |

Critical gaps: 0.

### Worktree parallelization strategy
Sequential implementation, no parallelization opportunity : un module principal (`apps/staff`) dont dépendent les petits changements d'`interventions`, `accounts` et `core`, dans une seule session de lot.

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

Hypothèse d'effort : rapports par défaut (fonctionnalité ~30x, tests ~50x, architecture ~5x).

- [ ] **T1 (P1, human: ~1 j / CC: ~40min)** — interventions (planning) — Lire les jours fermés au planning sans changer les règles de 002
  - Surfaced by: Architecture n°1 (R3), outside n°2 et n°3 (R7, R8)
  - Files: `apps/interventions/closures.py`, `availability.py`, `agenda.py`, `planning.py`, `absences.py`, gabarits du planning, `tests/interventions/conftest.py`, `tests/interventions/test_closed_days.py`, `tests/staff/test_planning_closed.py`
  - Verify: `pytest tests/interventions tests/staff -q` (assertions de 002 inchangées)
- [ ] **T2 (P1, human: ~4 h / CC: ~15min)** — core (migrations) — `CreateRowsForEach` et refus des opérations inconnues
  - Surfaced by: Architecture n°2 (R4), outside n°1 (R6)
  - Files: `apps/core/migration_operations.py`, `apps/core/migration_safety.py`, `tests/test_migration_safety.py`, `tests/staff/test_migration.py`
  - Verify: `pytest tests/test_migration_safety.py tests/staff/test_migration.py -q` (même règle que `pending_migrations` au déploiement)
- [ ] **T3 (P1, human: ~3 h / CC: ~15min)** — accounts, staff — Une seule source pour l'état du jour
  - Surfaced by: Step 0 n°1 (R1)
  - Files: `apps/accounts/presence.py` (supprimé), `apps/accounts/views_manage.py`, `apps/interventions/apps.py`, `apps/staff/presence.py`, tests déplacés
  - Verify: `pytest tests/accounts tests/staff -q`
- [ ] **T4 (P1, human: ~3 h / CC: ~15min)** — staff (droits) — Vue réduite du Bureau et 404 sur les désactivés
  - Surfaced by: Step 0 n°2 (R2), outside n°5 (R10)
  - Files: `apps/staff/views*.py`, gabarits `staff/`, `tests/staff/test_rights.py`
  - Verify: `pytest tests/staff/test_rights.py tests/test_access_inventory.py -q`
- [ ] **T5 (P1, human: ~3 h / CC: ~15min)** — interventions, staff — Garde de retrait d'une absence venue d'un congé
  - Surfaced by: outside n°4 (R9)
  - Files: `apps/interventions/absences.py`, `apps/interventions/views_planning.py`, `apps/staff/leave.py`, `apps/staff/apps.py`, `tests/staff/test_leave.py`
  - Verify: `pytest tests/staff/test_leave.py tests/interventions -q`
- [ ] **T6 (P1, human: ~4 h / CC: ~15min)** — staff (jours fériés) — Genève contre les dates officielles, phrase d'aide
  - Surfaced by: outside n°7 (R13), Test review (`tests/staff/test_holidays.py`)
  - Files: `apps/staff/holidays.py`, gabarit des jours fériés, `tests/staff/test_holidays.py`
  - Verify: `pytest tests/staff/test_holidays.py -q`
- [ ] **T7 (P2, human: ~2 h / CC: ~10min)** — staff (solde) — Avis et phrase sous les soldes
  - Surfaced by: outside n°6 (R11, R12)
  - Files: `apps/staff/balance.py`, gabarits des soldes, `tests/staff/test_balance.py`
  - Verify: `pytest tests/staff/test_balance.py -q`
- [ ] **T8 (P1, human: ~3 h / CC: ~15min)** — staff (purge) — Purge insensible à l'ordre, crochet de purge
  - Surfaced by: outside n°8a (R14), Test review (`tests/staff/test_purge.py`)
  - Files: `apps/staff/models.py` (`SET_NULL`), `apps/staff/apps.py`, `apps/core/management/commands/purge_expired.py`, `tests/staff/test_purge.py`
  - Verify: `pytest tests/staff/test_purge.py -q`
- [ ] **T9 (P2, human: ~1 h / CC: ~5min)** — docs — Risque résiduel du journal, hypothèse compte = employé
  - Surfaced by: Architecture n°3 (R5), outside n°8c et n°9 (R16, R17)
  - Files: `docs/project/decisions.md` (D-186), `docs/security/threat-model.md`, `specs/010-employes-conges/spec.md`
  - Verify: relecture
- [ ] **T10 (P2, human: ~1 h / CC: ~5min)** — tests (frontières) — `STAFF_LINKS`
  - Surfaced by: outside n°10a (R18)
  - Files: `tests/test_boundaries.py`
  - Verify: `pytest tests/test_boundaries.py -q`
- [ ] **T11 (P2, human: ~1 h / CC: ~5min)** — interventions (photos) — Paramètre `longest_side` pour `draft` et `thumbnail`
  - Surfaced by: Code quality n°1
  - Files: `apps/interventions/photos.py`, `tests/interventions/test_photos.py`
  - Verify: `pytest tests/interventions/test_photos.py -q`
- [ ] **T12 (P2, human: ~1 h / CC: ~5min)** — core (rubriques) — Retirer « Employés » et « Congés » des pages « Bientôt »
  - Surfaced by: Code quality n°2
  - Files: `apps/core/sections.py`, `apps/core/urls_soon.py`, `tests/core/`
  - Verify: `pytest tests/core -q`
- [ ] **T13 (P2, human: ~1 h / CC: ~5min)** — staff (performance) — Nombre de requêtes fixe pour `/employes/` et `/conges/`
  - Surfaced by: Performance n°1
  - Files: `tests/staff/test_queries.py`
  - Verify: `pytest tests/staff/test_queries.py -q`
- [ ] **T14 (P1, human: ~1 j / CC: ~40min)** — staff (parcours) — Tests des règles et parcours E2E demande → acceptation → planning
  - Surfaced by: Test review (17 manques, dont 1 E2E)
  - Files: `tests/staff/test_leave.py`, `tests/staff/test_employee.py`, `tests/staff/test_photo.py`, `tests/e2e/test_leave.py`
  - Verify: `pytest tests/staff -q` ; `pytest tests/e2e/test_leave.py`

Ces tâches sont reprises dans `tasks.md` (Spec Kit possède la liste ; ce tableau en donne l'origine).

### Unresolved decisions
Aucune : chaque choix de cette revue a une réponse (décisions automatiques autorisées).

### Completion summary
- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 3 issues found
- Code Quality Review: 2 issues found
- Test Review: diagram produced, 17 gaps identified
- Performance Review: 1 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 4 items proposed to user (R19 à R22 ; backlog du projet, pas de TODOS.md)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback completed (10 findings, resolved R6–R18) ; outside coverage unavailable
- Parallelization: 1 lanes, 0 parallel / 1 sequential
- Lake Score: 15/15 = answers picking a 10/10 option / answers scored for Completeness

Suppressed findings: none.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback completed, issues_found) | 10 findings, all resolved (R6–R18) |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 23 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback completed with 10 findings (1 High, 6 Medium, 3 Low), each resolved through the decision ledger (R6–R18); no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN (23 findings mapped to tasks T1–T14, every decision approved by authorized auto-decision) — eng review required

NO UNRESOLVED DECISIONS
