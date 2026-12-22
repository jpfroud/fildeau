# Implementation Plan: Intervention en une fois

**Branch**: `l4a-interventions` (lot L4a) | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/023-intervention-en-une-fois/spec.md`

## Summary

« Nouvelle intervention » (`/interventions/nouvelle/`) prend une partie facultative « Rendez-vous » : jours, moment ou heures, intervenants avec la journée de chacun, durée comptée et case « Travail déjà fait ». Un seul envoi crée l'intervention et, dans la même transaction, la planifie avec le cœur de « Planifier », règle la durée comptée et, pour un travail déjà fait, la passe « Terminée ». Rien de nouveau n'est enregistré : aucune table, aucune migration. Le double envoi réutilise le jeton d'envoi des formulaires du terrain (D-040). La journée de chacun est lue comme dans la vue du jour du planning, sans le motif d'absence ; une seule liste sert à « Nouvelle intervention » et à « Planifier ». Le planning (lot L4b) ouvre la page avec `?jour=…&personne=…&moment=…`.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001) ; HTMX déjà chargé par `base.html` (configuration stricte : `selfRequestsOnly`, ni `eval` ni scripts injectés).

**Primary Dependencies**: aucune nouvelle. Réutilise `services.submit_request`, `services.plan_intervention` (cœur `_plan_locked`), `corrections.set_counted` (D-262), `billing.apply(COMPLETE)`, `FieldSubmission` (D-040), `availability.lines_for` et `agenda` (spéc. 002).

**Storage**: PostgreSQL 18 ; aucune migration. Les jetons d'envoi vont dans la table existante `interventions_fieldsubmission` (research.md R2).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère : service (statuts, journal, notifications, durée comptée, tout ou rien, jeton rejoué, course de deux envois), formulaire (règles de « Travail déjà fait », préremplissage), vues (droits, messages, fragment), lignes de la journée (sans motif, « Disponible » aux seules conditions de la spéc. 002) ; E2E Playwright au téléphone (WebKit, 390 px) et au bureau (Chromium, 1280 px), dans l'image aux polices de la CI.

**Target Platform**: serveur Linux (image distroless) ; navigateurs récents au bureau, sur tablette et au téléphone.

**Project Type**: application web serveur (rendu HTML, HTMX pour un fragment).

**Performance Goals**: la journée de chacun en moins d'une seconde pour 10 intervenants (SC-005) : une lecture par source comme la vue du jour (affectations, absences, horaires, fermetures, étapes de chantier, demi-journées), aucune par intervenant.

**Constraints**: droits vérifiés par le serveur sur la page, l'envoi et le fragment (Bureau et Direction) ; rien n'est montré au terrain ; aucune migration (D-071 sans objet) ; frontières des couches inchangées (`tests/test_boundaries.py`) ; CSP inchangée ; mise en page de 390 à 1440 px sans règle au pixel (consigne du 22.12.2026 : la police de l'application changera).

**Scale/Scope**: une dizaine d'intervenants, quelques dizaines de créations par jour ; 1 route nouvelle (le fragment) ; 1 cause de planification nouvelle ; 0 table.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principe | Vérification | État |
|---|---|---|
| I. Produit vérifiable | Scénarios Given/When/Then et SC mesurables ; choix faits sans attendre consignés en décisions proposées (D-460 à D-467) ; chaque scénario a son essai | OK |
| II. Simplicité et réversibilité | Aucune app, table ni dépendance nouvelle ; le cœur de « Planifier », la durée comptée et la transition « Terminée » sont réutilisés tels quels ; sans la partie « Rendez-vous », la page se comporte comme avant (FR-019) | OK |
| III. Sécurité et confidentialité | Bureau et Direction seulement, vérifié par le serveur sur les trois points d'entrée ; journée de chacun sans motif d'absence (D-462) ; paramètres d'adresse lus strictement, jamais recopiés tels quels, ouverture de page sans écriture ; menaces TM-095 à TM-097 | OK |
| IV. Tests et CI | Négatifs (technicien, sous-traitant, valeurs fausses, envoi refusé sans création), concurrence (même jeton deux fois en même temps), E2E du parcours aux deux tailles ; aucun seuil abaissé | OK |
| V. Chaîne de production sûre | Aucune dépendance ; mêmes scans ; Gitleaks avant le premier envoi | OK |
| VI. Exploitation et durabilité des données | Aucune migration ni étape sur le serveur ; mise en ligne par D-078 seulement | OK |
| VII. Responsabilité humaine | Décisions « à valider au premier usage » ; rien n'attend JP pour la mise en ligne | OK |
| VIII. Connaissances et preuves | Spéc., recherche, modèle, contrat, guide et tâches dans `specs/023-intervention-en-une-fois/` ; conclusions de la revue du plan intégrées ici | OK |

## Project Structure

### Documentation (this feature)

```text
specs/023-intervention-en-une-fois/
├── spec.md              # clarifiée (D-460 à D-464)
├── plan.md              # ce fichier
├── research.md          # Phase 0 : R1 à R7
├── data-model.md        # Phase 1 : rien de nouveau enregistré
├── quickstart.md        # Phase 1 : parcours à la main
├── contracts/
│   └── routes.md        # page, envoi, fragment, paramètres d'adresse
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
apps/interventions/
├── creation.py                  # NOUVEAU : create_and_plan(), un seul envoi, tout ou rien
├── services.py                  # plan_intervention(…, cause="") : la cause passe au cœur
├── extensions.py                # ALREADY_DONE, cause « travail déjà fait »
├── agenda.py                    # parse_day() ; worker_lines(day) partagée avec day()
├── availability.py              # _absence_line sans parenthèses quand le motif est tu
├── forms_planning.py            # AppointmentFields (base) ; PlanForm ; NewAppointmentForm ; prefill()
├── views.py                     # create() : la partie « Rendez-vous » et le message
├── views_planning.py            # plan() : la liste partagée ; workers_day() (fragment GET)
├── urls.py                      # intervenants-du-jour/
└── templates/interventions/
    ├── request_form.html        # bloc de la partie « Rendez-vous » (création seulement)
    └── planning/
        ├── plan.html            # la liste partagée
        ├── _appointment.html    # NOUVEAU : jours, moment, heures (commun aux deux pages)
        └── _workers.html        # NOUVEAU : intervenants et journée de chacun (fragment)
apps/notifications/planning.py   # changes() : rien pour ALREADY_DONE
apps/core/static/core/site.css   # partie repliable, lignes de la journée (mise en page seulement)

tests/interventions/
├── test_create_once.py          # NOUVEAU : service, formulaire, vues, droits, jeton
└── test_workers_day.py          # NOUVEAU : lignes de la journée, fragment, « Planifier »
tests/notifications/             # cause ALREADY_DONE (fichier des notifications de planification)
tests/e2e/test_create_once.py    # NOUVEAU : parcours au téléphone et au bureau
```

**Structure Decision**: tout reste dans `apps/interventions`, qui possède la demande, la planification et la facturation ; `apps/notifications` ne gagne qu'une condition sur la cause. Le nouveau module `creation.py` évite un import circulaire (`corrections` et `billing` lisent `services`).

## Design

### Service : `creation.create_and_plan` (FR-004 à FR-008, FR-012, FR-016)

Une fonction, dans un `transaction.atomic()` (point de sauvegarde dans la transaction de la requête) :

1. contrôle du bureau ; jeton déjà vu → renvoi (étape 7) ;
2. `services.submit_request(data)` : création et journal « intervention.create » (inchangés) ;
3. si un jour ou un intervenant est donné : `services.plan_intervention(…, cause=…)`, avec la cause `ALREADY_DONE` pour un travail déjà fait et sans cause sinon ; mêmes contrôles (comptes du terrain, rendez-vous valide), même journal, mêmes alertes ;
4. si une durée comptée est donnée : `corrections.set_counted` (journal « intervention.counted ») ;
5. si « Travail déjà fait » : `billing.apply(COMPLETE)` (journal « intervention.status » Planifiée → Terminée) ;
6. `FieldSubmission(token, intervention, actor)` en dernier ;
7. `IntegrityError` sur la clé du jeton (deux envois simultanés) : le point de sauvegarde annule tout, y compris les notifications de la transaction ; le jeton trouvé rend l'intervention du premier envoi (même auteur) ou refuse (autre auteur).

Rend `Created(intervention, outcome, conflicts, absences, replayed)` ; `outcome` vaut `saved`, `planned`, `to_plan` ou `done`. Les règles de « Travail déjà fait » (dernier jour au plus aujourd'hui, heure de Genève ; au moins un intervenant ; un jour) sont vérifiées par le formulaire, puis de nouveau par le service.

### Notifications (FR-007, D-461)

`extensions.ALREADY_DONE` ; `notifications.planning.changes()` ne rend rien pour cette cause, comme pour une urgence (seulement les retraits, qu'une création n'a pas). Le passage à « Terminée » ne notifie déjà personne (`changes()` inchangé pour lui). Une planification ordinaire notifie comme « Planifier ».

### Formulaires (FR-001 à FR-003, FR-012, FR-013, FR-015)

- `AppointmentFields` : premier et dernier jour, moment, début et fin, intervenants, et le `clean()` qui construit le rendez-vous, tirés tels quels de `PlanForm`, qui en hérite (aucun changement de comportement, ses essais le gardent).
- `NewAppointmentForm(AppointmentFields)` : `counted` (même écriture que la fiche, `parse_counted`), `already_done` (case, avec son texte d'aide qui dit ce qui va se passer), `token` (jeton neuf à chaque affichage). Intervenants proposés : comptes actifs du terrain. Erreurs propres à « Travail déjà fait » sous leurs champs.
- `prefill(query)` : `jour` (lu par `agenda.parse_day`, la même lecture que `day_from` sans le repli sur aujourd'hui), `personne` (comptes actifs du terrain, répétable), `moment` (valeurs de `AppointmentSlot`), `debut` et `fin` (HH:MM, avec `heure` seulement) ; une valeur fausse est ignorée ; la première valeur valide d'un paramètre répété compte. Rend les valeurs initiales (la partie est toujours ouverte, D-467, 22.12.2026).

### Journée de chacun (FR-009 à FR-011, D-460, D-462, D-464)

- `agenda.worker_lines(day, *, reasons)` : la part de `agenda.day()` qui construit l'état de chaque intervenant, sortie telle quelle ; `day()` l'appelle avec les motifs, la liste sans. Une lecture par source, comme la vue du jour.
- `availability._absence_line` : sans motif, « Absent le matin » sans parenthèses.
- `views_planning.workers_day` (GET, Bureau et Direction) : `?start_date=AAAA-MM-JJ&workers=<id>…` (et `intervention=<numéro>` depuis « Planifier », pour garder ses intervenants déjà affectés, même désactivés) → le fragment `_workers.html` (cases cochées gardées). Un jour faux ou absent → les noms seuls. Contrat : [contracts/routes.md](contracts/routes.md).
- `_workers.html` : une case par intervenant, son nom en étiquette, sa journée en texte lié (`aria-describedby`) ; inclus par la création et par « Planifier » ; le champ du premier jour le recharge (`hx-get`, `hx-trigger="change"`, `hx-include` des cases) ; sans script, la journée est celle du jour affiché à l'ouverture.

### Vue et messages (FR-014, FR-015, FR-017 à FR-019)

`views.create` : les trois formulaires (demande, pièces jointes, rendez-vous) sont contrôlés ensemble ; erreurs sous leurs champs, partie ouverte si l'une y est. Après l'envoi : message selon `outcome` (« enregistrée », « enregistrée et planifiée le … », « reste à planifier, il manque … », « enregistrée et terminée : elle est dans « À facturer » »), puis une alerte par chevauchement et par absence (comme `_report`). Un envoi rejoué ouvre la fiche avec le message calculé de l'état enregistré, sans rajouter de pièces jointes.

### Gabarits et styles (FR-018)

Partie « Rendez-vous » : une carte toujours ouverte dans `request_form.html` (bloc rempli seulement à la création ; repliable et fermée par défaut jusqu'à la relecture de la PR 77, D-467) ; `_appointment.html` commun avec `plan.html`. Mise en page en flux (grilles qui passent à la ligne), cibles de 44 px au téléphone, en-tête, champs et bouton principal du balayage L2. Aucune largeur au pixel. Les deux champs d'heure (et les deux jours) sont alignés par le bas : une étiquette qui passe sur deux lignes (« Heure de début » dans Safari d'iPhone, défaut I-2 de la course bfcc337) ne décale plus les champs.

### Droits et menaces

TM-095 (journée des autres au mauvais compte), TM-096 (double envoi, doubles notifications), TM-097 (paramètres d'adresse détournés) dans `docs/security/threat-model.md`, chacune avec ses essais.

## Tranches d'implémentation

1. **Cœur** : `extensions.ALREADY_DONE`, `changes()`, `plan_intervention(cause)`, `creation.create_and_plan` et ses essais (statuts, journal, notifications, tout ou rien, jeton, course).
2. **Formulaires** : `AppointmentFields`, `PlanForm` hérité (essais existants verts), `NewAppointmentForm`, `prefill` et leurs essais.
3. **Page** : `views.create`, `request_form.html`, `_appointment.html`, messages ; essais des vues et des droits.
4. **Journée de chacun** : `worker_lines`, `_absence_line`, fragment, `_workers.html` dans les deux pages ; essais.
5. **E2E et captures** : parcours au téléphone (390 px) et au bureau ; captures avant et après à 390, 820, 1180, 1280 et 1440 px ; documentation (décisions, menaces, `current.md`).

## Complexity Tracking

Aucune violation de la constitution à justifier.

## Revue technique (/gstack-plan-eng-review, 22.12.2026)

Cible fixée : ce fichier (`specs/023-intervention-en-une-fois/plan.md`), avec research.md, data-model.md, contracts/routes.md, quickstart.md et spec.md. Consigne d'autonomie de JP (18.12.2026) : chaque recommandation est appliquée sans question (décision automatique autorisée) et consignée ci-dessous.

### Scope Challenge

- **Déjà là** : création (`services.py:217` `submit_request`), planification (`services.py:307` `plan_intervention`, `:379` `_plan_locked`), durée comptée (`corrections.py:219` `set_counted`), « Terminée » (`billing.py:219` `apply`), jeton d'envoi (`models.py:770` `FieldSubmission`, course traitée comme `stock/services.py:97`), journée d'un intervenant (`availability.py:158` `lines_for`, `agenda.py:339` `day`), HTMX chargé (`apps/core/templates/base.html:22`).
- **Complexité** : 15 fichiers touchés (2 gabarits et 1 module nouveaux), 3 classes ou services nouveaux (`create_and_plan`, `AppointmentFields`, `NewAppointmentForm`) : la porte de complexité s'ouvre. Question de structure (`plan-eng-review-structure`) décidée automatiquement : **arrangement d'origine**. Aucun arrangement plus petit ne garde les engagements : mettre `create_and_plan` dans `services.py` crée un import circulaire (`corrections.py:33` et `billing.py:30` importent `services`) ; renoncer aux deux gabarits partagés recopie les mêmes champs dans deux pages. Aucune coupe de fonctionnalité. Résultat : **scope accepted as-is**.
- **Recherche** : Aside indisponible, pas d'outil de recherche ici : « Search unavailable — proceeding with in-distribution knowledge only. » Motifs employés : point de sauvegarde Django dans `ATOMIC_REQUESTS` [Layer 1], jeton d'idempotence en clé primaire [Layer 1, déjà au dépôt], fragment HTMX en GET [Layer 1, déjà au dépôt].
- **TODOS.md** : absent du dépôt ; rien à reporter.

REALITY: premise-table pass unverified=0 prémisses vérifiées dans le code apps/interventions/services.py:307 apps/interventions/corrections.py:219 apps/interventions/billing.py:219 apps/interventions/models.py:770 apps/interventions/agenda.py:339
REALITY: already-done pass aucune création planifiée n'existe, la vue crée seulement apps/interventions/views.py:71
REALITY: surface-check pass interfaces lues plan_intervention, set_counted et apply apps/interventions/services.py:308 apps/interventions/corrections.py:219 apps/interventions/billing.py:219
REALITY: binding-decisions pass D-460 à D-464 respectées docs/project/decisions.md:576
REALITY: numbers pass 15 fichiers et 3 classes comptés sur la structure du projet specs/023-intervention-en-une-fois/plan.md:46
REALITY: deferred-asks pass rang 3 couvert par FR-001 à FR-019, aucune demande liée hors du plan specs/023-intervention-en-une-fois/spec.md:127
REALITY: pr-count pass une PR pour le lot L4a specs/023-intervention-en-une-fois/plan.md:140
REALITY: transaction-semantics finding versions relues et point de sauvegarde, voir R1 et R2 apps/interventions/corrections.py:222 apps/stock/services.py:97

### 1. Architecture

Deux formes comparées : **A (retenue)** `creation.create_and_plan(data, appointment, workers, counted, done, token, actor) -> Created` cache cinq étapes, le jeton, la course et la cause derrière un appel ; **B** l'enchaînement dans `views.create` (la vue connaîtrait l'ordre des étapes, les versions et le jeton, et ne serait vérifiable que par HTTP). A est plus profonde pour une surface plus petite, et L4b ou la création depuis un bon pourront l'appeler.

```text
POST /interventions/nouvelle/
  └─ views.create ── formulaires valides ? ── non → page, erreurs, rien de créé
        └─ creation.create_and_plan (point de sauvegarde)
             ├─ jeton déjà vu ? ─ même auteur → Created(replayed) ; autre → refus
             ├─ services.submit_request ............ « intervention.create »
             ├─ [jour ou intervenant] plan_intervention(cause) → Planifiée | À planifier, alertes
             ├─ [durée] corrections.set_counted(version relue)
             ├─ [déjà fait] billing.apply(COMPLETE, version relue) → Terminée
             └─ FieldSubmission(token) ─ IntegrityError (clé du jeton) → tout annulé → rejouer
```

Défaillance réaliste : un intervenant désactivé entre l'affichage et l'envoi → `_check_new_workers` refuse, le point de sauvegarde annule la création, la page revient avec l'erreur (essai prévu). Signaux d'alerte : (6) deux façons de créer → R3 ; (8) liste tenue à la main → les valeurs de `moment` viennent d'`AppointmentSlot`, les noms des paramètres sont figés par un essai ; aucun autre.

### 2. Qualité du code

Code partagé, deux appelants prouvés chacun : `AppointmentFields` (`PlanForm` existant, `forms_planning.py:32`, et le formulaire nouveau), `worker_lines` (`agenda.day`, `agenda.py:339`, et le fragment), `_appointment.html` et `_workers.html` (`plan.html` et `request_form.html`). Économie estimée : environ 60 lignes de champs et de gabarit non recopiées.

### 3. Essais

```text
CODE PATHS                                         USER FLOWS
[+] creation.create_and_plan                       [+] Saisir et planifier (US1)
  ├── [GAP] sans rendez-vous → À planifier           ├── [GAP] [→E2E] (browser) un envoi, fiche, message
  ├── [GAP] jour + intervenant → Planifiée, notif.   ├── [GAP] [→E2E] (browser) double clic → une seule
  ├── [GAP] jour seul / intervenant seul             └── [GAP] erreur → saisie gardée, rien de créé
  ├── [GAP] déjà fait (+ durée) → Terminée, 0 notif.[+] Journée de chacun (US2)
  ├── [GAP] refus (compte désactivé) → rien créé     ├── [GAP] [→E2E] (browser) le jour change, lignes à jour
  ├── [GAP] jeton rejoué même auteur / autre auteur  └── [GAP] « Planifier » montre la même liste
  └── [GAP] course : même jeton deux fois → une     [+] Préremplissage (US4), droits (US5)
[+] prefill / NewAppointmentForm                      ├── [GAP] valeurs justes, fausses, répétées
  └── [GAP] règles de « Travail déjà fait »           └── [GAP] technicien, sous-traitant : 403 partout
[+] agenda.worker_lines : [GAP] sans motif ; « Disponible » aux conditions de la spéc. 002
Régression : PlanForm (test_absences, test_continue_reasons, test_office_fieldwork, test_field_rights,
test_billing_lists, test_forms_frame) et agenda.day (test_agenda) inchangés et verts.
COVERAGE: 0/19 (fonction à écrire) | GAPS: 19 (4 E2E)
```

Contrat de non-régression (décision automatique, consigne d'autonomie) : `PlanForm` et la vue du jour gardent leur comportement ; leurs essais actuels passent sans changement d'attente, sauf le texte d'une absence sans motif qui n'existe pas dans la vue du jour.

### 4. Performance

`worker_lines` : un nombre fixe de lectures (affectations du jour, absences, horaires, fermetures, étapes, demi-journées, comptes), quel que soit le nombre d'intervenants ; un appel par changement de jour. Création : une dizaine d'écritures par envoi. Aucune requête dans une boucle (`agenda.py:355` construit les comptes une fois).

### Ce qui existe déjà

Repris tel quel : `submit_request`, `plan_intervention` (avec un paramètre `cause` en plus), `set_counted`, `billing.apply(COMPLETE)`, `FieldSubmission` et la course traitée comme au stock, `lines_for`, la vue du jour (dont `worker_lines` est extraite), HTMX déjà chargé. Rien n'est reconstruit ; seul l'enchaînement (`creation.py`) et les deux gabarits partagés sont nouveaux.

### Hors périmètre (NOT in scope)

- Boutons du planning qui appellent l'adresse préremplie : lot L4b (autre session), contrat déjà envoyé.
- Liste des urgences sur la même liste d'intervenants : L4b la reprend (D-464).
- Propositions tirées du texte d'un bon (rang 2, spéc. 009) : après L4a.
- Icônes, tuiles et voyants : lot L8.

### Défaillances

| Chemin | Défaillance réaliste | Essai | Traitement | Visible |
|---|---|---|---|---|
| Création planifiée | intervenant désactivé entre l'affichage et l'envoi | prévu | point de sauvegarde, erreur sur la page | oui |
| Double envoi | deux envois du même formulaire en même temps | prévu (deux connexions) | contrainte de la clé, rejeu | oui (même message) |
| Fragment de la journée | réseau coupé au changement de jour | non | la liste garde l'état d'avant ; le serveur vérifie tout à l'envoi | non, sans perte (D-032 : jamais bloquant) |
| Préremplissage | valeur fausse dans l'adresse | prévu | ignorée sans erreur | oui (champ vide) |
| Déjà fait | notification envoyée à tort | prévu | cause `ALREADY_DONE` | — |

Aucune lacune critique (aucune défaillance à la fois sans essai, sans traitement et silencieuse avec perte).

### Parallélisation

Sequential implementation, no parallelization opportunity (un seul module principal, `apps/interventions`, et au plus un sous-agent par session).

## Implementation Tasks
Synthesized from this review's findings. Each task derives from a specific finding above. Run with Claude Code or Codex; checkbox as you ship.

- [ ] **T1 (P1, human: ~1h / CC: ~10min)** — creation — relire la version entre les étapes
  - Surfaced by: Decision ledger R1 — corrections.py:221-222, billing.py:229
  - Files: apps/interventions/creation.py, tests/interventions/test_create_once.py
  - Verify: essai « déjà fait + durée comptée » sans StaleVersionError
- [ ] **T2 (P1, human: ~2h / CC: ~15min)** — creation — course du jeton reconnue par sa contrainte
  - Surfaced by: Decision ledger R2 — stock/services.py:44, :97
  - Files: apps/interventions/creation.py, tests/interventions/test_create_once.py
  - Verify: essai à deux connexions, une seule intervention ; autre IntegrityError relancée
- [ ] **T3 (P1, human: ~1h / CC: ~10min)** — views — un seul chemin de création au bureau
  - Surfaced by: Decision ledger R3 — views.py:76
  - Files: apps/interventions/views.py, tests/interventions/test_create_once.py
  - Verify: création sans rendez-vous protégée du double envoi
- [ ] **T4 (P2, human: ~1h / CC: ~10min)** — workers_day — même liste que « Planifier »
  - Surfaced by: Decision ledger R4 — forms_planning.py:94-97
  - Files: apps/interventions/views_planning.py, apps/interventions/forms_planning.py, tests/interventions/test_workers_day.py
  - Verify: intervenant affecté puis désactivé encore listé ; numéro inconnu → 404

_No new tasks from Performance._ Hypothèse d'effort : ratio fonctionnalité ~30x, essais ~50x.

### Unresolved decisions

Aucune.

## Decision ledger

### R0: structure (plan-eng-review-structure)
Finding: porte de complexité (15 fichiers, 3 classes), reviewer: plan-eng-review
Plan baseline: arrangement d'origine (Project Structure)
Runtime evidence: import circulaire si fusion dans services (corrections.py:33, billing.py:30)
Comparison grid: | Choix | Actuel | A | B | — | R0 structure | origine | origine (15 fichiers, 3 classes) | plus petit (impossible sans cycle) |
State: approved
Actual answer: A) Original arrangement — décision automatique (consigne d'autonomie de JP du 18.12.2026)
Accepted scope: arrangement d'origine

### R1: versions relues entre les étapes
Finding: 1, INFORMATIONAL, 9/10, corrections.py:221-222 `current = _locked(intervention, actor)` / `_check_version(current, version)` ; billing.py:229 `current = lock(intervention, version)` ; reviewer: plan-eng-review
Plan baseline: le plan enchaîne les étapes sans dire quelle version passer
Runtime evidence: chaque étape vérifie puis augmente `version` ; passer la version d'avant lève `StaleVersionError`
Comparison grid: | R1 | non dit | A : relire la version après chaque étape | B : rien |
State: approved
Actual answer: A) relire la version (lecture de la ligne verrouillée) après chaque étape — décision automatique
Accepted scope: `create_and_plan` relit `version` avant `set_counted` et `apply` ; essai « déjà fait + durée comptée » sans erreur

### R2: reconnaître la course du jeton par sa contrainte
Finding: 2, INFORMATIONAL, 8/10, stock/services.py:44 `ONE_SUBMISSION_PER_FORM = "interventions_fieldsubmission_pkey"`, :97 ; reviewer: plan-eng-review
Plan baseline: « IntegrityError sur la clé du jeton »
Runtime evidence: le stock filtre par le nom de la contrainte et relance toute autre erreur d'intégrité
Comparison grid: | R2 | non précisé | A : même filtre, sinon relancer | B : toute IntegrityError rejoue |
State: approved
Actual answer: A) — décision automatique
Accepted scope: filtre sur `interventions_fieldsubmission_pkey` ; autre erreur relancée ; essai de course (deux connexions)

### R3: un seul chemin de création au bureau
Finding: 3, INFORMATIONAL, 8/10, views.py:76 `intervention = services.submit_request(form.cleaned_data, actor=request.user)` ; reviewer: plan-eng-review
Plan baseline: la vue appelle `create_and_plan` « après l'envoi »
Runtime evidence: aujourd'hui la vue appelle `submit_request` directement
Comparison grid: | R3 | deux chemins possibles | A : la vue passe toujours par create_and_plan (jeton compris) | B : seulement avec un rendez-vous |
State: approved
Actual answer: A) — décision automatique
Accepted scope: `views.create` appelle toujours `create_and_plan` ; une création sans rendez-vous est aussi protégée du double envoi

### R4: même liste d'intervenants dans le fragment de « Planifier »
Finding: 4, INFORMATIONAL, 7/10, forms_planning.py:94-97 `Q(is_active=True, is_field_worker=True) | Q(pk__in=assigned)` ; reviewer: plan-eng-review
Plan baseline: paramètre `intervention` du fragment (contracts/routes.md)
Runtime evidence: un intervenant affecté puis désactivé reste proposé sur « Planifier »
Comparison grid: | R4 | contrat écrit | A : fragment lu par `visible_intervention` (404 inconnu), même requête | B : comptes actifs seulement |
State: approved
Actual answer: A) — décision automatique
Accepted scope: le fragment reconstruit la requête de `PlanForm` ; essai d'un intervenant désactivé gardé

Approval readiness: PASS (R0 à R4, décisions automatiques autorisées par la consigne d'autonomie de JP du 18.12.2026)

## Completion summary

- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 7/7 applicable rows emitted (`PLAN_REALITY: phase=eng rows=7/7 missing=none unverified=0 verdict=complete`), 0 unverified premises
- Architecture Review: 2 issues found (R2, R3)
- Code Quality Review: 2 issues found (R1, R4)
- Test Review: diagram produced, 19 gaps identified (toute la fonction est à écrire ; plan d'essais enregistré pour /qa)
- Performance Review: 0 issues found
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de TODOS.md au dépôt)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex, unavailable (Codex absent ; le repli natif, un agent Plan, n'a pas rendu de rapport complet en cinq minutes, aucun crédit)
- Parallelization: 1 lane, 0 parallel / 1 sequential
- Lake Score: N/A (aucune réponse notée en complétude)

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex, `/plan-eng-review` outside voice | Independent 2nd opinion | 1 | unavailable | — |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 23 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review, unavailable (Codex absent ; repli natif sans rapport complet en cinq minutes), aucune constatation retenue.
- **VERDICT:** aucune revue CLEAR ; les 23 constatations de la revue technique sont reprises en tâches (T1 à T4) et dans le plan d'essais — eng review required.
- **Revue du code** (`/gstack-review`, 22.12.2026, diff de `l4a-interventions` depuis la tête de L1) : un constat informatif, corrigé : au téléphone, une valeur effacée du journal se lisait comme la valeur du moment ; elle se lit désormais « avant → (vide) », et une cellule vide ne décale plus la suivante. Vérifié par l'E2E au téléphone (intervenant retiré dans « Planifier »). Audit des cas limites sans autre constat ; voix extérieure indisponible (Codex absent).

NO UNRESOLVED DECISIONS
