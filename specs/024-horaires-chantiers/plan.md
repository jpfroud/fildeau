# Implementation Plan: Moment des étapes de chantier et ouvriers prévenus

**Branch**: `024-horaires-chantiers` (dossier `specs/024-horaires-chantiers/`) | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/024-horaires-chantiers/spec.md` (clarifiée : D-492 à D-496, FR-024 ajoutée le 22.12.2026)

## Summary

Deux demandes du client, rangs 4 et 5 de la relecture (constats C3 et C6) :

- **Moment d'une étape** : une étape de chantier reçoit un moment commun à tous ses jours, avec le vocabulaire et les règles du créneau d'un rendez-vous de dépannage : « Toute la journée » (par défaut, comportement d'aujourd'hui), « Matin », « Après-midi », « Heures précises » (de 10:00 à 15:30). Le moment compte partout où une étape occupe quelqu'un : planning du bureau (semaine à la demi-journée, jour, mois), disponibilité de la vue du jour, accueil et planning du technicien et du sous-traitant, frise de la fiche, heures du chantier (D-264) et avertissement donné à « Planifier » un dépannage (D-275, FR-024).
- **Ouvriers prévenus** : un technicien ou un sous-traitant de l'équipe d'une étape reçoit un message (cloche, et appareil s'il l'a activé) quand il est ajouté ou retiré, quand les dates ou le moment de son étape changent, quand le chantier est annulé ou réactivé ; un seul message par personne et par enregistrement, du type le plus fort ; jamais pour une étape terminée ou passée, ni pour l'auteur ; jamais d'adresse, de nom ni de prix (D-095, D-494 à D-496).

Approche : trois champs ajoutés à l'étape (`apps/worksites`), avec la validation des rendez-vous partagée (`apps/interventions/appointments.py`) ; le registre des étapes que lit le planning (`apps/interventions/sites.py`) porte le moment, sans que le planning importe les chantiers ; une règle unique dit, pour chaque jour, la partie du jour couverte par le moment ; les heures d'un chantier répartissent la journée comptée selon le moment (D-498) ; une porte nouvelle `apps/worksites/notify.py` regroupe les changements d'un enregistrement et prévient les auditeurs après la validation, comme `apps/timesheets/notify.py` (D-499). Deux migrations d'ajouts seulement (étape ; sortes de notifications), aucune dépendance nouvelle.

## Technical Context

**Language/Version**: Python 3.14, Django 5.2 LTS (ADR-0001)

**Primary Dependencies**: aucune nouvelle. HTMX 2 inchangé ; aucun script en ligne (CSP stricte) : le choix du moment est un groupe de boutons radio et deux heures, sans JavaScript.

**Storage**: PostgreSQL 18. Migration `worksites/00NN_step_moment` (numéro libre suivant au moment du développement : la branche `l5-chantiers` ajoute déjà `0004_usual_steps` à `0006_document_step`, et le premier lot fusionné garde son numéro) : champs `slot` (texte, `db_default` « journee »), `start_time`, `end_time` (heures, vides) et deux contraintes, comme le rendez-vous d'une intervention ([data-model.md](data-model.md)). Migration `notifications/00NN_crew_kinds` : choix du type seulement. Ajouts seulement, compatibles avec la version en service (D-071 ; une étape créée par l'ancienne version reçoit « journee » de la base).

**Testing**: pytest + pytest-django sur PostgreSQL éphémère ; dates et heures fixées dans chaque essai (`today=`, `now=` passés, heure des objets créés fixée), aucun essai ne dépend du jour où il tourne :

- moment : choix, heures, erreurs sous les champs, refus au terrain (403, rien ne change), historique « Moment de l'étape modifié », « Nouveau chantier » avec ses étapes proposées ;
- règles par jour : partie du jour d'un moment selon les horaires de l'entreprise, jour ouvert le matin seulement (FR-008), sans horaires ;
- planning : barres à la demi-journée (semaine), vue du jour (« Sur chantier le matin », « Disponible » l'après-midi), mois, accueil du technicien et du sous-traitant dans l'ordre de la journée ;
- avertissement de D-275 selon le moment (FR-024, US2 scénario 5) ;
- heures d'un chantier (US4, toutes les valeurs de la spécification ; « Toute la journée » identique sur les essais existants de `tests/timesheets`) ;
- messages : chaque sorte, regroupement par personne et par enregistrement, ordre des types, étape terminée ou passée, auteur, sous-traitant d'une autre équipe, compte désactivé, accès fermé, lien vers une fiche que la personne ne voit plus, contrôle automatique des textes (SC-005) ;
- essais à nombre de requêtes fixe : planning, accueil du terrain, fiche, liste des notifications — inchangés.

Playwright (axe) : le Bureau règle « Matin » sur une étape, la semaine montre la demi-barre, l'accueil du technicien écrit « Matin », sa cloche reçoit le message ; écrans touchés à 320, 390, 820, 1180, 1280 et 1440 px (SC-006). Libellés E2E ambigus corrigés (« Début » contre « Heure de début »).

**Target Platform**: serveur Linux (image distroless) ; navigateurs de bureau et mobiles récents.

**Project Type**: application web serveur (rendu HTML).

**Performance Goals**: aucune requête de plus sur les pages du planning, de l'accueil du terrain, de la fiche du chantier et de la liste des notifications (le moment vient avec l'étape déjà lue ; les horaires de l'entreprise sont déjà lus par page). Les messages partent après la validation de l'enregistrement : la réponse au Bureau n'attend aucun envoi vers les appareils.

**Constraints**:

- frontière : `interventions` ne connaît pas `worksites` (registre `sites.py`) ; `worksites` ne connaît pas `notifications` (porte `notify.py`, auditeur inscrit au démarrage) ;
- texte vers l'appareil : type et numéro seulement ; cloche : numéro, libellé, dates et moment des étapes, avec le nom et la rue du chantier connus à l'envoi (D-625, qui y remplace D-495), jamais un prix ni un client (D-095) ;
- droits côté serveur : seuls la Direction et le Bureau règlent le moment (politique `office` des formulaires d'étape) ;
- mise en page à toutes les tailles, sans réglage au pixel (police plus étroite à venir, lot L8) ; classes nouvelles préfixées `stp-` ;
- aucune donnée réelle ni nom du client.

**Scale/Scope**: une dizaine d'utilisateurs ; quelques dizaines d'étapes ouvertes ; 5 sortes de notifications nouvelles ; aucune adresse (route) nouvelle ; une dizaine de pages et fragments touchés ([contracts/ui.md](contracts/ui.md)).

## Constitution Check

*GATE: avant la phase 0, revu après la phase 1.*

- **I. Produit vérifiable** : chaque histoire a son essai indépendant (dates et heures fixées) ; les valeurs de la spécification (4 h 30, 3 h 30, « Disponible » l'après-midi, un seul message) sont des essais ; décisions techniques consignées (D-497 à D-499). ✅
- **II. Simplicité et réversibilité** : trois champs sur une table existante, une porte de 100 lignes environ, aucune dépendance ; « Toute la journée » garde exactement le comportement d'aujourd'hui ; retirer le lot laisse des colonnes inutilisées et des notifications lisibles. ✅
- **III. Sécurité par conception** : droits vérifiés côté serveur (formulaires d'étape en politique `office`, 403 au terrain avec essais négatifs) ; textes minimaux vérifiés automatiquement sur des données distinctives ; destinataires restreints à l'équipe de l'étape, comptes actifs et accès ouverts ; lien seulement vers une fiche encore visible ; menace TM-104. ✅
- **IV. Tests et CI** : essais d'abord pour les règles (partie du jour, heures, messages), essais négatifs de droits, E2E du parcours, essais à nombre de requêtes fixe ; aucun contrôle affaibli. ✅
- **V. Chaîne sûre** : aucune dépendance ni action CI nouvelle. ✅
- **VI. Exploitation et données** : deux migrations d'ajouts, compatibles avec la version en service (`db_default`) ; rien à faire sur le serveur ; une erreur d'envoi est journalisée par son type, sans donnée, et ne défait pas l'enregistrement. ✅
- **VII. Responsabilité humaine** : D-492 à D-499 restent « à valider au premier usage » par JP et le client. ✅
- **VIII. Connaissances et preuves** : décisions, menace, contrôles et spécification mis à jour avec le code ; conclusions des revues GStack intégrées ici. ✅

Revue après la phase 1 : aucune violation ; la seule complexité nouvelle (un enregistrement qui regroupe les changements de plusieurs services) est justifiée ci-dessous.

## Project Structure

### Documentation (this feature)

```text
specs/024-horaires-chantiers/
├── spec.md
├── plan.md              # ce fichier
├── research.md          # phase 0 : décisions R1 à R12
├── data-model.md        # phase 1 : champs, contraintes, registre, sortes
├── quickstart.md        # phase 1 : parcours de validation
├── contracts/
│   ├── ui.md            # formulaires, textes et pages touchées
│   └── crew-notify.md   # porte des messages d'équipe (worksites → notifications)
├── checklists/
│   └── requirements.md
└── tasks.md             # /speckit-tasks (pas encore)
```

### Source Code (repository root)

```text
apps/interventions/
├── appointments.py      # validation du créneau extraite (slot_errors) ; StepMoment (règle et mots du moment)
├── sites.py             # SiteSpan : moment, minutes, texte
├── planning.py          # jours occupés selon le moment, barres à la demi-journée, accueil du terrain
├── availability.py      # DaySite avec moment ; lignes et plages libres
├── agenda.py            # jour et mois du bureau
├── absences.py          # _site_alerts selon le moment (FR-024)
└── templates/interventions/  # barres, lignes du jour, accueil du terrain (_lists.html, _site_card.html)
apps/worksites/
├── models.py            # Step.slot, start_time, end_time + contraintes
├── migrations/00NN_step_moment.py
├── forms.py             # StepForm et PlannedStepForm : moment
├── services.py          # add_step, update_step (moment au journal), remove_step, cancel, restore → notify
├── notify.py            # NOUVEAU : enregistrement, regroupement, envoi après validation
├── provider.py          # SiteSpan avec le moment
├── sheets.py            # historique « Moment de l'étape modifié »
├── views.py             # enregistrements ouverts par les vues (« Nouveau chantier » et ses étapes)
└── templates/worksites/ # formulaire d'étape, étapes proposées, frise
apps/timesheets/
├── rules.py             # DayCount.free : plages de base sans intervention
└── sites.py             # répartition selon le moment (D-498)
apps/notifications/
├── models.py            # 5 sortes nouvelles ; KindInfo
├── migrations/00NN_crew_kinds.py
├── services.py          # sous-traitants admis pour ces sortes ; lignes sans titre ni rue
├── crews.py             # NOUVEAU : auditeur de worksites.notify
└── apps.py              # inscription de l'auditeur
tests/
├── interventions/       # test_step_moment_planning.py (nouveau), test_availability.py, test_agenda.py, test_planning_sites.py, test_planning_views.py, test_home_phone.py, test_field_screens.py, test_field_rights.py
├── worksites/           # test_crew_notify.py (nouveau), test_steps.py, test_office_gestures.py, test_views_field.py
├── subcontractors/      # test_home.py, test_signals.py (lu par l'essai dérivé de RV3)
├── timesheets/          # test_sites_moment.py (nouveau)
├── notifications/       # test_crews.py (nouveau : textes, place, destinataires, liens)
├── test_migration_safety.py  # migrations d'ajouts
├── test_boundaries.py   # porte WORKSITE_DOORS
└── e2e/                 # test_step_moment.py ; libellés de test_worksites.py
```

**Structure Decision**: monolithe Django existant. Le moment vit dans `apps/worksites` (propriétaire des étapes) ; ses règles par jour vivent dans `apps/interventions` (planning, qui lit les étapes par son registre) parce que le planning, la disponibilité, l'accueil du terrain et les heures en ont besoin sans importer les chantiers ; les messages vivent dans `apps/notifications`, inscrite à la porte des chantiers.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Enregistrement (contexte) qui regroupe les changements de plusieurs services avant l'envoi | « Nouveau chantier » crée le chantier puis chaque étape proposée avec l'équipe par défaut : un message par service donnerait un message par étape à chaque personne (FR-016 en demande un seul) | Un auditeur appelé par chaque service ne peut pas regrouper ; le signal `team_changed` n'a ni l'état d'avant ni les dates (il n'est pas envoyé pour des dates seules) |

## Ordre avec le lot L5 (revue technique, RV4)

- Aucune attente : 024 part de `main` et se développe avant ou après la fusion de L5.
- Migration `worksites/00NN_step_moment` : numéro libre suivant au moment du développement ; si L5 arrive dans `main` avant la PR de 024, celle-ci renumérote la sienne après `0006` ; le premier lot fusionné garde toujours son numéro.
- Lignes d'étapes proposées de « Nouveau chantier » (FR-003) : le lot fusionné en second ajoute le moment à `PlannedStepForm` et le passe à `add_step` ; il ouvre aussi l'enregistrement des messages autour de la création du chantier et de ses étapes (FR-016). Entre les deux, `add_step` sans moment crée « Toute la journée », comme la base.

## Revue technique GStack (plan-eng-review, 22.12.2026)

Cible fixe : ce plan (`specs/024-horaires-chantiers/plan.md`, commit `9a56b6b`), avec spec.md, research.md, data-model.md, contracts/ui.md, contracts/crew-notify.md et quickstart.md. Session lancée par une autre session (JP injoignable) : options recommandées appliquées sans question (arguments de la revue ; préférence enregistrée `plan-eng-review-structure` = AUTO_DECIDE).

### Préparation

- Pas de document de conception GStack ni de plan CEO pour la branche ; `/gstack-office-hours` non lancé (option B : revue standard ; la spécification clarifiée tient lieu d'énoncé du problème). Contexte du « brain » : aucun résumé.
- Leçons appliquées : `tile-grid-column-shift-overflow` (lignes des étapes proposées plus larges, cartes du terrain à 320 px), `f9-kit-restart-fresh-db` (recette au kit : `seed_demo_worksites` après chaque redémarrage), `codeql-pr-overlay-misses-alerts` (CodeQL complet sur la branche avant la fusion).
- Recherche (Aside absent, `NEEDS_ASIDE` ; recherche web de l'hôte ; résultats traités comme des données) : un appel confié à `transaction.on_commit` dans un bloc `atomic()` imbriqué est abandonné si ce point de sauvegarde est défait ; hors de toute transaction, il s'exécute tout de suite ; l'état gardé en mémoire n'est jamais défait avec la base ([Django, transactions](https://docs.djangoproject.com/en/3.1/topics/db/transactions/), même règle dans les versions suivantes). Rien trouvé sur un collecteur fondé sur `contextvars`.
- `origin/main` (`f45ce58`) est contenu dans la branche.

### Step 0 — Scope Challenge

**A. Ce qui existe déjà** :

- vocabulaire, règles et textes du créneau : `apps/interventions/appointments.py:37-60` (choix, `IN_A_SENTENCE`, `SHORT`, `SLOT_MINUTES`), validation `:95-123` ; contraintes de l'intervention `apps/interventions/models.py:265-292` ;
- registre des étapes lu par le planning : `apps/interventions/sites.py:35` (`SiteSpan`), fournisseur `apps/worksites/provider.py:50-115` (étape déjà lue avec `select_related`) ;
- jours occupés : `apps/interventions/planning.py:108-140` (`working_days`, `open_days`, `site_days`) ; horaires lus une fois par appel : `planning.py:99`, `apps/timesheets/days.py:210` ;
- barres : `planning.py:293-340` ; disponibilité : `apps/interventions/availability.py:130` (`DaySite`), `:158-200` (`lines_for`, retour anticipé `:183`), `:203` (`free_ranges`) ; accueil du terrain : `planning.py:627-650` et `interventions/field/_lists.html:5-6` ;
- avertissement de D-275 : `apps/interventions/absences.py:215-235` ;
- heures d'un chantier : `apps/timesheets/sites.py:105-170` (partage `:162-165`), journée comptée `apps/timesheets/rules.py:110` (avec `live` pour une semaine validée, `days.py:269`) ;
- porte après validation : `apps/timesheets/notify.py` ; frontières `tests/test_boundaries.py:316-325` ;
- notifications : `apps/notifications/services.py:85-125` (`notify`, sous-traitants limités `:112-113`, texte tronqué `:110`), `:322-340` (`link`, fiche si visible), `:386-405` (`rows`, nom et rue du chantier ajoutés) ;
- historique : `apps/worksites/sheets.py:348` (`FIELD_NAMES`), `:425-432` ;
- étapes proposées de « Nouveau chantier » : branche `l5-chantiers`, `apps/worksites/views.py:265-273` (une étape par ligne, équipe par défaut), migrations `0004` à `0006`.

**Changements minimaux** : chaque ajout sert une exigence de la spécification ; rien à reporter sans casser une histoire (US1 à US5 sont toutes demandées par l'appelant).

**Complexité** [estimé, depuis l'arborescence du plan] : environ 24 fichiers existants retouchés et 4 nouveaux (deux modules, deux migrations), plus les essais ; classes nouvelles : `StepMoment`, l'enregistrement et `CrewChange`, l'auditeur. Le seuil (8 fichiers, 2 classes) est dépassé : aucune coupe de fonction proposée (toutes demandées) ; question de structure tranchée en RV0.

**TODOS** : pas de `TODOS.md` (le backlog est `docs/plans/backlog.md`). **Distribution** : aucun artefact nouveau ; rien à poser sur le serveur.

**Réalité** :

| Prémisse | Affirmation du plan | Reçu | Verdict |
|---|---|---|---|
| P1 | `worksites` peut importer `interventions` | `tests/test_boundaries.py:5-6`, `apps/worksites/files.py:17` | vrai |
| P2 | le planning ne doit pas importer `worksites` | `tests/test_boundaries.py:5-6` | vrai |
| P3 | les étapes occupent des journées entières aujourd'hui | `apps/interventions/planning.py:331` | vrai |
| P4 | une étape empêche tout « Disponible » | `apps/interventions/availability.py:183-184` | vrai |
| P5 | les heures se partagent à parts égales par jour | `apps/timesheets/sites.py:162-165` | vrai |
| P6 | une semaine validée garde son calcul du moment | `apps/timesheets/days.py:269` | vrai |
| P7 | `notify` écarte les sous-traitants hors des groupes | `apps/notifications/services.py:112-113` | vrai |
| P8 | la liste ajoute le nom et la rue d'un chantier visible | `apps/notifications/services.py:401-402` | vrai |
| P9 | la cloche est tronquée à 200 caractères | `apps/notifications/services.py:110`, `models.py:15` | vrai |
| P10 | la requête de la page est une transaction | `config/settings.py:174` | vrai |
| P11 | L5 crée les étapes proposées par `add_step` avec l'équipe par défaut | `l5-chantiers` : `apps/worksites/views.py:265-273` | vrai |
| P12 | un sous-traitant voit la fiche d'un chantier de son équipe (`worksites_visible_to`) | non lu dans cette revue | non vérifié |

unverified=1

REALITY: premise-table pass 12 prémisses, 11 vraies, unverified=1 (P12, à vérifier par l'essai du lien) specs/024-horaires-chantiers/plan.md:184
REALITY: already-done pass rien sur le moment ni sur les messages d'étape dans origin/main (f45ce58, contenu dans la branche) apps/worksites/models.py:213
REALITY: surface-check pass aucune route ni commande nouvelle ; transaction.on_commit et ATOMIC_REQUESTS vérifiés config/settings.py:174
REALITY: binding-decisions pass aucune décision de branche enregistrée ; D-492 à D-496 respectées docs/project/decisions.md:524
REALITY: numbers pass migrations de L5 0004 à 0006 [measured: ls], sortes de 24 caractères au plus [measured], porte d'environ 100 lignes [estimated] apps/notifications/models.py:219
REALITY: deferred-asks pass hors périmètre écrit par l'appelant (moment par jour, heures par personne, SMS, D-101) specs/024-horaires-chantiers/spec.md:193
REALITY: pr-count pass une PR (pas de .gstack/ship-policy.json, une PR par vague) specs/024-horaires-chantiers/plan.md:3
REALITY: transaction-semantics finding relevés gardés en mémoire hors du point de sauvegarde (RV2) specs/024-horaires-chantiers/research.md:72

**B. Complexité** : aucune coupe ; structure gardée (RV0).

**C. Constats** : aucun constat propre au Step 0 au-delà de RV0. Résultat : **scope accepted as-is**.

### Section 1 — Architecture

`[CRITICAL] (confidence: 9/10) apps/interventions/planning.py:336-338 — « room = min(...) - start » puis « width = max(end - start + 1, min(wanted, room)) » : une barre s'allonge dans la place libre pour écrire son libellé ; la demi-barre d'une étape « Matin » s'étendrait sur l'après-midi libre (jusqu'à la barre suivante), ce que FR-009 et le scénario 1 de l'US2 interdisent.` → RV1.

`[INFORMATIONAL] (confidence: 7/10) specs/024-horaires-chantiers/research.md:72 (R9) — « à la sortie sans erreur, l'enregistrement calcule un changement par personne » : les relevés sont gardés en mémoire ; un service dont l'effet est défait par un point de sauvegarde (bloc atomic imbriqué rattrapé par l'appelant) laisserait son relevé et un message partirait pour un changement qui n'a pas eu lieu (la doc de Django : l'état en mémoire n'est pas défait). Aucune vue des chantiers n'utilise de point de sauvegarde aujourd'hui (apps/worksites/views.py, aucun transaction.atomic) : défaut latent.` → RV2.

`[INFORMATIONAL] (confidence: 7/10) specs/024-horaires-chantiers/contracts/crew-notify.md:16 — « step_before(step) / step_after(step) » : deux appels par geste (module peu profond), et deux mécanismes pour « l'équipe a changé » (signal team_changed et porte) qu'un service nouveau peut oublier l'un sans l'autre.` → RV3.

`[INFORMATIONAL] (confidence: 9/10) specs/024-horaires-chantiers/plan.md:31 — l'ordre avec L5 n'est pas écrit : les lignes d'étapes proposées n'existent que dans l'autre lot, et la spécification (spec.md:196) veut le moment « quel que soit l'ordre de fusion ».` → RV4.

**Deux formes** (une porte nouvelle, `apps/worksites/notify.py`) :

- forme A (retenue) : un enregistrement ouvert par la vue ; chaque service relève sa ou ses étapes ; à la validation, un message regroupé par personne est confié aux auditeurs ; interface : `record`, `watch`, deux relevés du chantier, `register` (RV3) ;
- forme B : une table de sortie (`CrewEvent`) écrite dans la transaction par chaque service, lue et regroupée après la validation (par l'app des notifications) ; défaite naturellement avec la base, rejouable, mais une table, une migration et un nettoyage de plus.

Profondeur : A cache le regroupement, l'ordre des types, les filtres (terminée, passée, auteur) et les textes derrière cinq fonctions ; B cache autant derrière une table plus une lecture. Choix : A, avec les relevés confiés à `transaction.on_commit` (RV2), qui donne à A la propriété utile de B (un relevé défait avec son point de sauvegarde) sans table.

**Huit signaux** : 1 peu profond → RV3 (`watch`) ; 2 fuite d'information → le moment a un seul propriétaire de son vocabulaire et de sa règle du jour (RV5) ; 3 découpage temporel : non ; 4 méthode qui ne fait que passer : l'auditeur des notifications traduit seulement un changement en `notify` (adaptateur voulu, frontière) ; 5 propriété partagée : non (seul `notify.py` calcule les changements) ; 6 deux façons → RV3 (essai dérivé des services qui envoient `team_changed`) ; 7 internes importables : `tests/test_boundaries.py` n'admet que la porte (`WORKSITE_DOORS`) ; 8 liste tenue à la main : les types de changement des chantiers et les sortes des notifications → un essai vérifie que chaque type a sa sorte.

Panne réaliste par chemin nouveau : envoi vers l'appareil en panne (le service push est déjà isolé, la cloche reste) ; auditeur qui lève (journalisé par son type, l'enregistrement reste) ; horaires de l'entreprise absents (séparation à midi) ; semaine validée sans plage libre (partage à parts égales).

```text
Vue (POST bureau) ──► notify.record(actor) ──────────────────────────────┐
  │                                                                       │
  ├─► services.add_step / update_step / remove_step / cancel / restore    │
  │      verrou du chantier ; écritures ; journal                         │
  │      watch(step) : avant ─► écritures ─► après                        │
  │      └─► transaction.on_commit(relevé)   (abandonné avec son          │
  │                                           point de sauvegarde)        │
  └─► sortie sans erreur : transaction.on_commit(envoi groupé) ◄─────────┘
                                   │ (après la validation de la requête)
                                   ▼
        regroupement : une personne, un chantier, le type le plus fort
        filtres : étape terminée, passée avant et après, auteur
                                   │
                                   ▼
        auditeurs inscrits ── notifications.crews ── notify(personne, sorte,
        (erreur : journalisée par son type)          chantier, faits) ── push
```

Dispositions : RV1 acceptée (D1), RV2 acceptée (D2), RV3 acceptée (D3), RV4 acceptée (D4).

Précision de RV1 à la réunion avec la spécification 025 (22.12.2026) : la demi-barre garde sa largeur exacte en plein ; son nom passe dans une rallonge pâle sur la demi-journée libre (décision 28), qui ne se lit pas comme du temps pris (FR-009). Une étape à heures précises sur deux moitiés n'est pas rallongée.

### Section 2 — Qualité du code

`[INFORMATIONAL] (confidence: 8/10) specs/024-horaires-chantiers/data-model.md:21 — « StepMoment (apps/interventions/sites.py) » : la règle du moment vivrait loin du vocabulaire des créneaux (apps/interventions/appointments.py:37-60), avec des textes refaits (« Matin », « le matin », « 10:00–15:30 ») : deux foyers pour une même règle.` → RV5.

`[INFORMATIONAL] (confidence: 8/10) apps/notifications/services.py:110 — « text = KINDS[kind].bell.format(number=number, facts=facts)[:MAX_TEXT] » : la cloche coupe en silence à 200 caractères ; le repli « nombre d'étapes » de R11 doit se décider avant, avec la place laissée par le début du texte.` → RV6.

Code partagé (grille) : `slot_errors` a deux appelants vérifiés ou proposés (`Appointment.validate`, `appointments.py:95-123`, existant ; `StepForm`, `PlannedStepForm` et `Step.clean`, proposés par R2) ; contrat : erreurs par champ, mêmes messages, aucun effet ; lignes [estimé] : environ 15 déplacées, 5 ajoutées, 15 évitées dans `worksites` ; risque : un message des rendez-vous qui change change aussi celui des étapes (voulu par FR-005). Acceptée dans R2 (pas de choix nouveau).

Dispositions : RV5 acceptée (D5), RV6 acceptée (D6).

### Section 3 — Essais

Cadre : pytest + pytest-django (manage.py, pyproject.toml), Playwright pour l'E2E.

```text
CHEMINS DU CODE (proposés)                              PARCOURS
[+] appointments.slot_errors / StepMoment               [+] Bureau règle le moment (US1)
  ├── [★★★ TESTED] créneau d'un rendez-vous (existant)    ├── [GAP] étape : Matin, Heures précises, erreurs sous les champs
  ├── [GAP] séparation : horaires, matin seul, aucun      ├── [GAP] Nouveau chantier : moment par ligne
  └── [GAP] occupation (FR-008)                           └── [GAP] [→E2E] (browser) bureau → semaine → accueil → cloche
[+] planning._bars                                      [+] Planning du bureau (US2)
  ├── [★★ TESTED] étape d'une journée entière (existant)  ├── [GAP] demi-barre de largeur fixe (RV1)
  └── [GAP] demi-barres jour par jour, flèches            └── [GAP] jour : « Disponible » l'après-midi (SC-002)
[+] availability.lines_for / free_ranges                [+] Terrain (US3)
  ├── [★★★ TESTED] rendez-vous et absences (existant)     ├── [GAP] ordre de la journée avec les dépannages
  └── [GAP] étape partielle, retour anticipé, ordre       └── [GAP] sous-traitant : ses étapes seulement
[+] absences._site_alerts                               [+] Heures (US4)
  ├── [★★ TESTED] journées entières (existant)            └── [GAP] 4 h 30 et 3 h 30 ; semaine validée ; sans plage libre
  └── [GAP] chevauchement selon le moment, texte
[+] timesheets.sites (D-498)                            [+] Messages (US5)
  ├── [★★★ TESTED] journée entière, partage (existant)    ├── [GAP] un message par personne (Nouveau chantier)
  └── [GAP] morceaux, prorata, validée                    ├── [GAP] terminée, passée, auteur, autre équipe, accès fermé
[+] worksites.notify (nouveau)                            └── [GAP] message lisible sans lien (fiche plus visible)
  ├── [GAP] imbriqué, service seul, sortie sur erreur
  ├── [GAP] point de sauvegarde défait : rien (RV2)
  └── [GAP] auditeur qui lève : journalisé
[+] notifications.crews et notify
  └── [GAP] textes sans nom, rue ni montant (SC-005) ; sous-traitants admis pour ces sortes seulement

COVERAGE: 5/31 chemins couverts (16 %) | Code : 5/19 | Parcours : 0/12
QUALITY: ★★★:3 ★★:2 ★:0 | GAPS: 26 (1 E2E)
```

Legend: ★★★ behavior + edge + error  |  ★★ happy path  |  ★ smoke check
[→E2E] = needs integration test  |  [→EVAL] = needs LLM eval

Règle de non-régression : le contrat approuvé est déjà dans la spécification (FR-004, SC-003 : une étape « Toute la journée » se comporte exactement comme aujourd'hui) ; il est repris sans question : les essais existants du planning, de la disponibilité, de l'avertissement, des heures et des notifications passent sans changement de valeur, et chaque règle nouvelle a un cas « Toute la journée » comparé au résultat d'avant (RV7, porté sans question). Essais à nombre de requêtes fixe à garder : `tests/worksites/test_provider.py`, `tests/timesheets/test_days.py`, `tests/interventions/test_team_day.py`, `test_field_actions.py`, `test_search.py`, `test_colors.py`. Aucun LLM touché. Essais rendus caducs : aucun. Plan d'essai : fichier de l'état GStack (voir sorties).

Dispositions : lacunes couvertes par les essais requis des histoires (approuvés avec la spécification) et par RV1, RV2, RV6 ; RV7 porté.

### Section 4 — Performance

`[INFORMATIONAL] (confidence: 8/10) apps/timesheets/days.py:210 et apps/interventions/planning.py:99 — « hours = company_hours_by_weekday() » et « days = company_hours() » : chacune lit les horaires ; la séparation du matin et l'occupation (R3, R4) relues à part ajouteraient une requête par page ou par calcul d'heures.` → RV8.

Pas d'autre constat : le moment vient avec l'étape déjà lue ; les messages partent après la réponse, une lecture et une écriture par personne (équipes de quelques personnes).

Dispositions : RV8 acceptée (D8).

### Avis extérieur (outside voice)

Outside voice unavailable: codex not installed, native Plan fallback gave no complete report within five minutes (stopped). Fix: install the codex CLI for an external outside voice. Continuing to planning decisions and Approval readiness. (OUTSIDE_VOICE_UNAVAILABLE)

Résultat inscrit au journal des revues (`codex-plan-review`, `unavailable`) ; aucun constat extérieur, aucune couverture extérieure revendiquée.

## Decision ledger

### RV0: Structure des fichiers
Finding: complexité (Step 0) ; reviewer plan-eng-review
Plan baseline: arborescence du plan (plan.md, Project Structure)
Runtime evidence: inconnu (code futur)
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV0 arrangement | 24 fichiers retouchés, 4 nouveaux | inchangé | auditeur des notifications versé dans `services.py` (un fichier de moins) |
| RV1 à RV8 | en attente | inchangés, en attente | inchangés, en attente |

Question D0:
D0 — Projet : spécification 024. ELI10 : le plan touche beaucoup de fichiers parce que le moment compte à beaucoup d'endroits ; on pourrait ranger l'auditeur des messages dans le gros fichier des notifications, mais il y mêlerait une autre affaire. Recommandation : A, parce qu'aucun arrangement plus petit ne garde chaque chose à sa place. Pending remedies not decided here: RV1, RV2, RV3, RV4, RV5, RV6, RV8.
Header: Structure
Options:
A) Original arrangement (recommended)
Arborescence du plan ; effort identique ; risque faible ; entretien : un module par affaire.
B) Smaller arrangement
Auditeur dans `apps/notifications/services.py` ; un fichier de moins ; mélange les messages des chantiers au cœur des notifications.

State: approved
Actual answer: A — auto-décision, préférence `plan-eng-review-structure` = AUTO_DECIDE (gstack-question-preference --check, 22.12.2026)
Accepted scope: arborescence du plan inchangée
History: aucune

### RV1: Largeur des barres d'une étape partielle
Finding: CRITICAL, confidence 9/10, apps/interventions/planning.py:336-338 ; reviewer plan-eng-review
Plan baseline: research.md R5 (« une barre par jour occupé montré, sur la ou les moitiés que le moment touche »)
Runtime evidence: `_bars` allonge toute barre dans la place libre (planning.py:336-338)
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV1 largeur | allongée dans la place libre | exacte (demi-journées couvertes), libellé abrégé, texte entier dans l'infobulle | allongée comme les autres |

Question D1:
D1 — Projet : spécification 024. ELI10 : au planning, une barre trop courte pour son texte s'étire sur le vide à côté ; pour une étape du matin, elle couvrirait l'après-midi, qui doit rester libre à l'œil. Recommandation : A, parce que FR-009 l'exige. Pros / cons : ✅ A montre la vérité ; ❌ A écrit moins de texte dans la barre. Net : A.
Header: Barres partielles
Options:
A) Largeur exacte (recommended)
Les barres d'une étape partielle ne s'allongent jamais ; libellé « Matin », « 10:00 » ou « … » ; infobulle entière ; essai de la largeur. Effort CC : quelques minutes.
B) Comme aujourd'hui
Barres allongées ; contraire à FR-009.

State: approved
Actual answer: A — auto-décision (consigne de l'appelant : options recommandées)
Accepted scope: R5 précisé : largeur exacte des barres partielles ; essai unitaire de `_bars` (début, largeur) et contrôle visuel à 390 px
History: aucune

### RV2: Relevés défaits avec leur point de sauvegarde
Finding: INFORMATIONAL, confidence 7/10, research.md:72 ; reviewer plan-eng-review ; preuve : documentation de Django
Plan baseline: R9 (relevés en mémoire, envoi calculé à la sortie de l'enregistrement)
Runtime evidence: aucune vue des chantiers n'utilise de point de sauvegarde aujourd'hui
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV2 relevés | en mémoire | confiés à `transaction.on_commit` par le service, dans sa transaction ; l'envoi groupé confié en dernier | en mémoire, règle écrite « pas de point de sauvegarde autour d'un service » |

Question D2:
D2 — Projet : spécification 024. ELI10 : si un morceau d'un enregistrement est annulé par la base, la mémoire ne l'oublie pas ; un message partirait pour rien. En confiant chaque relevé à Django, il disparaît avec le morceau annulé. Recommandation : A, parce que c'est la règle de Django elle-même, sans table de plus. Net : A.
Header: Relevés
Options:
A) Relevés à la validation (recommended)
Chaque service confie son relevé à `transaction.on_commit` ; l'enregistrement confie l'envoi groupé en dernier ; essai avec un point de sauvegarde défait. Effort CC : quelques minutes.
B) Règle écrite
Garder la mémoire et interdire les points de sauvegarde ; fragile.

State: approved
Actual answer: A — auto-décision (consigne de l'appelant)
Accepted scope: R9 et contracts/crew-notify.md précisés ; essai « point de sauvegarde défait : aucun message »
History: aucune

### RV3: Interface de la porte et deux mécanismes
Finding: INFORMATIONAL, confidence 7/10, contracts/crew-notify.md:16 ; reviewer plan-eng-review
Plan baseline: `step_before(step)` / `step_after(step)` ; signal `team_changed` gardé à côté
Runtime evidence: `tests/subcontractors/test_signals.py` classe déjà chaque service (envoie ou non `team_changed`)
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV3 interface | deux appels par étape | `watch(step)` (avant à l'entrée, relevé à la sortie) | inchangée |
| RV3 garde | aucune | essai : tout service qui envoie `team_changed` relève aussi ses étapes (liste lue de l'essai des signaux) | aucune |

Question D3:
D3 — Projet : spécification 024. ELI10 : un seul geste pour suivre une étape, et un essai qui rappelle d'ajouter le relevé quand un service change une équipe. Recommandation : A. Net : A.
Header: Porte
Options:
A) watch et essai dérivé (recommended)
Une construction par étape ; essai qui dérive la liste des services de celle des signaux. Effort CC : quelques minutes.
B) Comme le plan
Deux appels ; oubli possible.

State: approved
Actual answer: A — auto-décision (consigne de l'appelant)
Accepted scope: contrat de la porte : `record`, `watch`, `worksite_cancelled`, `worksite_restored`, `register` ; essai dérivé de `test_signals`
History: aucune

### RV4: Ordre avec le lot L5
Finding: INFORMATIONAL, confidence 9/10, plan.md:31 ; reviewer plan-eng-review
Plan baseline: migration numérotée après L5 ; ordre des lots non écrit
Runtime evidence: lignes d'étapes proposées seulement dans `l5-chantiers`
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV4 ordre | non écrit | aucune attente : 024 part de `main` ; le lot fusionné en second ajoute le moment aux lignes proposées ; numéro de migration pris au développement | 024 attend la fusion de L5 |

Question D4:
D4 — Projet : spécification 024. ELI10 : l'autre lot ajoute les étapes proposées de « Nouveau chantier » ; celui qui arrive le second y ajoute le moment, sans s'attendre. Recommandation : A, parce que la spécification le prévoit et que la valeur par défaut couvre l'entre-deux. Net : A.
Header: Ordre L5
Options:
A) Sans attente (recommended)
Moment par défaut « Toute la journée » pour toute étape créée sans lui ; tâche conditionnelle pour les lignes proposées.
B) Attendre L5
Rien ne commence avant la fusion de L5.

State: approved
Actual answer: A — auto-décision (consigne de l'appelant)
Accepted scope: section « Ordre avec L5 » ajoutée au plan
History: aucune

### RV5: Un seul foyer pour la règle du moment
Finding: INFORMATIONAL, confidence 8/10, data-model.md:21 ; reviewer plan-eng-review
Plan baseline: `StepMoment` dans `apps/interventions/sites.py`
Runtime evidence: vocabulaire et textes des créneaux dans `appointments.py:37-60`, sans dépendance de modèle
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV5 foyer | `sites.py` | `appointments.py` (règle et textes avec ceux des créneaux ; `sites.py` porte la valeur) | `sites.py` |

Question D5:
D5 — Projet : spécification 024. ELI10 : la règle et les mots du moment vont à côté de ceux du créneau, pour qu'un changement des uns se voie des autres. Recommandation : A. Net : A.
Header: Foyer
Options:
A) appointments.py (recommended)
Une seule maison pour les mots et les règles ; pas d'import nouveau (les horaires passent en valeurs).
B) sites.py
Deux maisons.

State: approved
Actual answer: A — auto-décision (consigne de l'appelant)
Accepted scope: data-model.md et plan mis à jour ; textes tirés de `SHORT`, `IN_A_SENTENCE` et de l'écriture des heures des rendez-vous
History: aucune

### RV6: Place du texte de la cloche
Finding: INFORMATIONAL, confidence 8/10, apps/notifications/services.py:110 ; reviewer plan-eng-review
Plan baseline: R11 (« au-delà de 200 caractères, le nombre d'étapes »)
Runtime evidence: coupe silencieuse à 200 caractères
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV6 place | non bornée par les faits | faits bornés à 200 moins le début du texte, repli sur le nombre avant `notify` ; essai au bord | coupe de `notify` |

Question D6:
D6 — Projet : spécification 024. ELI10 : un message trop long serait coupé au milieu d'un mot ; on compte la place avant d'écrire. Recommandation : A. Net : A.
Header: Texte cloche
Options:
A) Compter avant (recommended)
Les faits connaissent leur place ; repli sur le nombre ; essai à 199, 200 et 201 caractères.
B) Laisser couper
Texte tronqué en silence.

State: approved
Actual answer: A — auto-décision (consigne de l'appelant)
Accepted scope: R11 précisé ; essai du bord
History: aucune

### RV7: Contrat de non-régression « Toute la journée »
Finding: règle de non-régression (Section 3) ; reviewer plan-eng-review
Plan baseline: FR-004 et SC-003, approuvés avec la spécification (clarifiée le 22.12.2026)
Runtime evidence: essais existants du planning, de la disponibilité, de l'avertissement, des heures et des notifications
Comparison grid: contrat approuvé repris tel quel (aucune option)
Question D7: aucune (contrat approuvé porté sans question)
Header: —
Options: —

State: approved
Actual answer: porté — FR-004 et SC-003 de la spécification
Accepted scope: essais existants inchangés et verts ; un cas « Toute la journée » par règle nouvelle, comparé au résultat d'avant
History: aucune

### RV8: Horaires lus une fois
Finding: INFORMATIONAL, confidence 8/10, apps/timesheets/days.py:210, apps/interventions/planning.py:99 ; reviewer plan-eng-review
Plan baseline: « aucune requête de plus » (Technical Context)
Runtime evidence: deux lectures existantes des horaires, une par chemin
Comparison grid:

| Choix | Actuel | A | B |
|---|---|---|---|
| RV8 lecture | non dit | `planning.opening()` rend jours et demi-journées d'une lecture ; les heures reprennent les horaires de la feuille (`days.read`) | relire à part |

Question D8:
D8 — Projet : spécification 024. ELI10 : les horaires sont déjà lus ; on les réutilise au lieu de les relire. Recommandation : A. Net : A.
Header: Horaires
Options:
A) Réutiliser (recommended)
Aucune requête de plus ; essais à nombre fixe inchangés.
B) Relire
Une requête de plus par page ou par calcul.

State: approved
Actual answer: A — auto-décision (consigne de l'appelant)
Accepted scope: R3, R4 et R8 précisés ; essais à nombre de requêtes fixe inchangés
History: aucune

### RV9: Revue suivante (navigation)
Finding: Next Steps — Review Chaining ; reviewer plan-eng-review
Plan baseline: cycle du projet : `/speckit-checklist`, `/speckit-tasks`, `/speckit-analyze`, puis développement
Runtime evidence: `/plan-design-review` non installé (`./setup --add-include plan-design-review` pour l'ajouter) ; `/gstack-plan-ceo-review` installé
Comparison grid: navigation seulement (aucun remède)
Question D9:
D9 — Projet : spécification 024. ELI10 : la revue technique est faite ; on peut demander une revue « produit », ou passer à la suite du cycle (liste de contrôle, tâches, analyse). Recommandation : prêt à développer, parce que le périmètre vient des demandes du client déjà relues (rangs 4 et 5) et a été clarifié.
Header: Suite
Options:
A) /gstack-plan-ceo-review
Revue produit facultative.
B) Ready to implement (recommended)
Suite du cycle Spec Kit ; `/gstack-ship` à la fin.

State: approved
Actual answer: B — auto-décision (consigne de l'appelant : options recommandées, sans question)
Accepted scope: aucun changement du plan (navigation)
History: aucune

Approval readiness: PASS — RV0 (D0, préférence AUTO_DECIDE), RV1 à RV6 et RV8 (D1 à D6, D8 : auto-décisions autorisées par l'appelant), RV7 (contrat FR-004 et SC-003 de la spécification clarifiée, porté), RV9 (D9, navigation).

## Revue : sorties

### NOT in scope

- Un moment différent pour chaque jour d'une étape : hors périmètre de la spécification (demande de l'appelant).
- Des heures précises pour une seule personne de l'équipe : hors périmètre (le moment vaut pour toute l'équipe).
- Messages par SMS ou par e-mail : hors périmètre (cloche et appareil seulement, D-095).
- Alerte de retard d'une étape (D-101) : autre lot.
- Messages pour le libellé, la fin annoncée, terminer, rouvrir, l'équipe par défaut, le responsable : exclus par D-496.
- Rappel avant le début d'une étape : non demandé.

### What already exists

Voir « Step 0 — Scope Challenge », point A : chaque élément y est nommé avec son emplacement. Réemplois retenus : le vocabulaire et la validation des créneaux (`slot_errors`, R2 ; grille dans la Section 2), le registre des étapes du planning, la lecture unique des horaires, `notify` et `link` des notifications, la forme de porte de `timesheets/notify.py`. Rien n'est refait à côté.

### Diagrams

- Porte des messages : schéma de la Section 1 (enregistrement, relevés confiés à la validation, envoi groupé, auditeurs).
- À commenter dans le code par un court schéma : `apps/worksites/notify.py` (ordre des appels à la validation : relevés, puis envoi) et `apps/timesheets/sites.py` (morceaux libres de la journée, prorata, parts égales).

### Failure modes

| Chemin nouveau | Panne réaliste | Essai ou garde | Vu par l'utilisateur |
|---|---|---|---|
| Formulaire du moment | « Heures précises » sans heure ou fin avant début | validation commune (`slot_errors`), essais | erreur sous le champ |
| Barres de la semaine | demi-barre allongée sur l'après-midi | RV1, essai de `_bars` | visible (mauvais affichage), couvert par l'essai |
| Disponibilité | « Disponible » perdu ou donné à tort | scénarios de SC-002, essais de `lines_for` | silencieux sans essai : couvert |
| Avertissement D-275 | avertissement manquant ou de trop | essais de FR-024 | silencieux sans essai : couvert |
| Heures D-264 | part fausse, semaine validée changée | valeurs de l'US4, cas validé, cas sans plage libre | silencieux sans essai : couvert |
| Porte des messages | point de sauvegarde défait, auditeur qui lève | RV2 (essai), erreur journalisée par son type | rien (aucun message, la page répond) |
| Envoi vers l'appareil | service d'envoi en panne | traitement existant de `notify` | la cloche reste |
| Migration | version en service qui crée des étapes | `db_default` « journee », essai de sûreté des migrations | rien |

Critical gaps : 0 (toute panne silencieuse a son essai prévu).

### Worktree parallelization strategy

| Step | Modules touched | Depends on |
|------|----------------|------------|
| A. Moment de l'étape | `apps/worksites/` (modèle, migration, formulaires, services), `apps/interventions/appointments.py`, registre | — |
| B. Vues du planning et du terrain | `apps/interventions/` (planning, disponibilité, avertissement, agenda, gabarits) | A |
| C. Heures D-264 | `apps/timesheets/` | A |
| D. Messages d'équipe | `apps/worksites/notify.py`, `apps/worksites/services.py`, `apps/notifications/` | A |

**Parallel lanes** : Lane A : A (modules partagés) ; Lane B : B ; Lane C : C ; Lane D : D (retouche `services.py` après A).
**Execution order** : A d'abord ; puis B, C et D en parallèle ; fusion des trois ; essais E2E à la fin.
**Conflict flags** : `apps/worksites/services.py` (A puis D) ; `apps/interventions/appointments.py` (A, lu par B et C). En pratique, une seule session et dans cet ordre : le poste est à 100 %.

### Unresolved decisions

Aucune.

### Completion summary

- Step 0: Scope Challenge — scope accepted as-is
- Reality rows: 8/8 applicable rows emitted (`PLAN_REALITY`), 1 unverified premise (P12)
- Architecture Review: 4 issues found (RV1 à RV4)
- Code Quality Review: 2 issues found (RV5, RV6)
- Test Review: diagram produced, 26 gaps identified (code nouveau ; couverts par les essais requis des histoires, RV1, RV2, RV6 et le contrat RV7)
- Performance Review: 1 issue found (RV8)
- NOT in scope: written
- What already exists: written
- TODOS.md updates: 0 items proposed to user (pas de `TODOS.md` ; rien de reporté)
- Failure modes: 0 critical gaps flagged
- Unresolved decisions: 0 in this review
- Outside voice: codex not installed → native Claude subagent fallback (Plan) started, no complete report within five minutes (stopped) ; unavailable
- Parallelization: 4 lanes, 3 parallel / 1 sequential
- Lake Score: N/A (aucune réponse notée en complétude)

## Implementation Tasks

Synthesized from this review's findings. Each task derives from a specific
finding above. Run with Claude Code or Codex; checkbox as you ship.

- [ ] **T1 (P1, human: ~2h / CC: ~15min)** — interventions/planning — Garder la largeur exacte des barres d'une étape partielle
  - Surfaced by: Section 1 — `apps/interventions/planning.py:336-338` (RV1)
  - Files: `apps/interventions/planning.py`, `tests/interventions/test_step_moment_planning.py`
  - Verify: essai de `_bars` (début et largeur d'une demi-barre « Matin » à côté d'un après-midi libre) ; contrôle visuel à 390 px
- [ ] **T2 (P1, human: ~3h / CC: ~20min)** — worksites/notify — Confier les relevés à la validation et l'envoi groupé en dernier
  - Surfaced by: Section 1 — `research.md` R9 (RV2)
  - Files: `apps/worksites/notify.py`, `tests/worksites/test_crew_notify.py`
  - Verify: essai « point de sauvegarde défait : aucun message » ; ordre relevés puis envoi
- [ ] **T3 (P2, human: ~2h / CC: ~15min)** — worksites/notify — Donner `watch(step)` et `added(step)` aux services ; essai dérivé des signaux
  - Surfaced by: Section 1 — `contracts/crew-notify.md` (RV3)
  - Files: `apps/worksites/notify.py`, `apps/worksites/services.py`, `tests/worksites/test_crew_notify.py`
  - Verify: tout service qui envoie `team_changed` (liste de `tests/subcontractors/test_signals.py`) fait aussi ses relevés
- [ ] **T4 (P2, human: ~1h / CC: ~10min)** — worksites/views — Réunir le moment et les étapes proposées de L5 (lot fusionné en second)
  - Surfaced by: Section 1 — `plan.md` « Ordre avec le lot L5 » (RV4)
  - Files: `apps/worksites/forms.py`, `apps/worksites/views.py`, `apps/worksites/migrations/`
  - Verify: « Nouveau chantier » avec trois étapes proposées : moment de chaque ligne, un seul message par personne ; `makemigrations --check`
- [ ] **T5 (P2, human: ~1h / CC: ~10min)** — interventions/appointments — Ranger `StepMoment` à côté des créneaux, mots tirés de leurs textes
  - Surfaced by: Section 2 — `data-model.md` StepMoment (RV5)
  - Files: `apps/interventions/appointments.py`, `apps/interventions/sites.py`
  - Verify: essais de `window`, `occupies`, `when`, `in_a_sentence`
- [ ] **T6 (P2, human: ~1h / CC: ~10min)** — notifications/crews — Compter la place des faits avant `notify`
  - Surfaced by: Section 2 — `apps/notifications/services.py:110` (RV6)
  - Files: `apps/notifications/crews.py`, `tests/notifications/test_crews.py`
  - Verify: essai à 199, 200 et 201 caractères ; repli sur le nombre d'étapes
- [ ] **T7 (P1, human: ~2h / CC: ~15min)** — tests — Tenir le contrat « Toute la journée » sans régression
  - Surfaced by: Section 3 — règle de non-régression (RV7)
  - Files: essais existants du planning, de la disponibilité, de l'avertissement, des heures et des notifications ; un cas par règle nouvelle
  - Verify: essais existants inchangés et verts ; cas « Toute la journée » égal au résultat d'avant
- [ ] **T8 (P2, human: ~1h / CC: ~10min)** — interventions, timesheets — Lire les horaires une seule fois
  - Surfaced by: Section 4 — `apps/timesheets/days.py:210`, `apps/interventions/planning.py:99` (RV8)
  - Files: `apps/interventions/planning.py` (`opening`), `apps/timesheets/sites.py`
  - Verify: essais à nombre de requêtes fixe inchangés (`tests/worksites/test_provider.py`, `tests/timesheets/test_days.py`, `tests/interventions/test_team_day.py`…)

Hypothèse des durées : rapport humain ÷ CC de 20 à 30 (fonctions et corrections avec essais).

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | codex (not installed) → native Claude subagent fallback, `/plan-eng-review` | Independent 2nd opinion | 1 | unavailable (native fallback: no complete report within five minutes) | — |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN (PLAN) | 8 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — (not installed) | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** codex, plan-review phase — not installed (unavailable); native Claude subagent fallback started, then stopped by the five-minute timer without a complete report; no outside findings, no outside coverage claimed.
- **VERDICT:** no review CLEAR — Eng Review ISSUES OPEN: its 8 findings are all accepted and mapped to tasks T1 to T8, so eng review required.

NO UNRESOLVED DECISIONS
