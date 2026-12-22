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
- `prefill(query)` : `jour` (lu par `agenda.parse_day`, la même lecture que `day_from` sans le repli sur aujourd'hui), `personne` (comptes actifs du terrain, répétable), `moment` (valeurs de `AppointmentSlot`), `debut` et `fin` (HH:MM, avec `heure` seulement) ; une valeur fausse est ignorée ; la première valeur valide d'un paramètre répété compte. Rend les valeurs initiales et dit si la partie s'ouvre (au moins une valeur valide).

### Journée de chacun (FR-009 à FR-011, D-460, D-462, D-464)

- `agenda.worker_lines(day, *, reasons)` : la part de `agenda.day()` qui construit l'état de chaque intervenant, sortie telle quelle ; `day()` l'appelle avec les motifs, la liste sans. Une lecture par source, comme la vue du jour.
- `availability._absence_line` : sans motif, « Absent le matin » sans parenthèses.
- `views_planning.workers_day` (GET, Bureau et Direction) : `?start_date=AAAA-MM-JJ&workers=<id>…` (et `intervention=<numéro>` depuis « Planifier », pour garder ses intervenants déjà affectés, même désactivés) → le fragment `_workers.html` (cases cochées gardées). Un jour faux ou absent → les noms seuls. Contrat : [contracts/routes.md](contracts/routes.md).
- `_workers.html` : une case par intervenant, son nom en étiquette, sa journée en texte lié (`aria-describedby`) ; inclus par la création et par « Planifier » ; le champ du premier jour le recharge (`hx-get`, `hx-trigger="change"`, `hx-include` des cases) ; sans script, la journée est celle du jour affiché à l'ouverture.

### Vue et messages (FR-014, FR-015, FR-017 à FR-019)

`views.create` : les trois formulaires (demande, pièces jointes, rendez-vous) sont contrôlés ensemble ; erreurs sous leurs champs, partie ouverte si l'une y est. Après l'envoi : message selon `outcome` (« enregistrée », « enregistrée et planifiée le … », « reste à planifier, il manque … », « enregistrée et terminée : elle est dans « À facturer » »), puis une alerte par chevauchement et par absence (comme `_report`). Un envoi rejoué ouvre la fiche avec le message calculé de l'état enregistré, sans rajouter de pièces jointes.

### Gabarits et styles (FR-018)

Partie « Rendez-vous » : un `details` repliable dans `request_form.html` (bloc rempli seulement à la création), fermé par défaut ; `_appointment.html` commun avec `plan.html`. Mise en page en flux (grilles qui passent à la ligne), cibles de 44 px au téléphone, en-tête, champs et bouton principal du balayage L2. Aucune largeur au pixel.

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
