# Plan : rendez-vous simples dans l'agenda et échéance d'une offre

**Branche** : `s025-rendez-vous` | **Date** : 22.12.2026 | **Spécification** : [spec.md](spec.md)

**Entrée** : spécification 025 (rangs 6 et 20 du plan des manques, demandes C5 et D30), D-523 à
D-528. Choix techniques dans [research.md](research.md) (R1 à R13), modèle dans
[data-model.md](data-model.md), adresses dans [contracts/routes.md](contracts/routes.md), essais
dans [quickstart.md](quickstart.md).

## Résumé

Un **rendez-vous simple** (`Meeting`) est noté par le bureau ou la Direction : titre, sorte, jours,
moment ou heures, personnes, lieu et note. Il vit dans l'app `interventions`, à côté des absences,
parce que tout ce qui le montre y est déjà : semaine, mois, jour, disponibilité, accueil du terrain
(R1). Il prend la forme d'un créneau (`appointments.Appointment`), si bien que les barres, les
chevauchements et « Qui est disponible » le traitent avec les règles des interventions (R4, R6).
Une « Offre à rendre » est un `Meeting` sans personne ni moment, qui paraît dans « Échéances
chantiers » (R8). Les notifications passent par un écouteur inscrit, comme celles du planning (R7).

## Contexte technique

- **Langage et cadre** : Python 3.14, Django 5.2, PostgreSQL 18, HTMX ; gabarits Django
  (échappement automatique), CSP stricte (aucun style en ligne).
- **Stockage** : deux migrations additives, compatibles avec la version en service (D-071) :
  `interventions/0011_meetings` (tables du rendez-vous et de ses personnes) et
  `notifications/0011_meetings` (trois sortes et une colonne facultative). Numéros libres dans
  toutes les branches au 22.12.2026 (`notifications` 0009 et 0010 pris ailleurs) ; le premier lot
  fusionné garde son numéro, l'autre renumérote.
- **Essais** : pytest (unitaires et intégration sur PostgreSQL éphémère), Playwright (E2E dans les
  polices de la CI, pire cas fixe à 320 px), balayage des droits.
- **Cible** : le serveur actuel, sans changement (ni Caddy, ni service, ni variable).
- **Échelle** : une dizaine de personnes, quelques rendez-vous par semaine ; une lecture de plus
  par vue du planning, jamais une par personne.

## Constitution

| Principe | Vérification |
|---|---|
| I. Produit vérifiable | Scénarios de la spécification en essais ; D-523 à D-528 à valider au premier usage. |
| II. Simplicité | Pas d'app nouvelle ni de registre de plus : le modèle rejoint les absences (R1). |
| III. Sécurité | Droits côté serveur et par objet (R10) ; aucun prix ni facturation ; sous-traitant hors de la liste fermée ; essais négatifs. |
| IV. Essais | Unitaires, intégration, E2E et droits pour chaque tranche ; rien d'affaibli. |
| VI. Données | Migrations additives ; jamais d'effacement : retrait daté au journal. |
| Contraintes propres | Dépôt public : données fictives seulement ; aucun nom du client. |

Aucune exception : la section « Complexité » reste vide.

## Structure

```text
apps/interventions/
├── models.py            # Meeting, MeetingKind (avec Absence)
├── meetings.py          # lectures (semaine, jour, mois, accueil, disponibilité) et services
├── forms_meetings.py    # MeetingForm, HandForm
├── views_meetings.py    # nouveau, fiche, modifier, retirer, rendue
├── urls_planning.py     # routes planning/rendez-vous/
├── extensions.py        # register_meeting_listener / meeting_changed
├── planning.py          # lignes et barres de la semaine, conflits, accueil du terrain
├── agenda.py            # mois (personnes prises, « Offre ») et jour (liste, disponibilité)
├── availability.py      # « En rendez-vous … » et plages libres
├── workday.py           # journée de chaque personne avant une urgence
└── templates/interventions/meetings/   # formulaire, fiche, retrait, carte, barre
apps/notifications/      # sortes « Rendez-vous », lien et titre lus selon les droits
apps/worksites/provider.py            # « Échéances chantiers » avec les offres
apps/core/static/core/site.css        # partie « Rendez-vous », toutes tailles au même endroit
tests/interventions/test_meetings_*.py, tests/notifications/, tests/worksites/, tests/e2e/
```

## Conception par tranche

1. **Modèle et migrations** : `Meeting` et contraintes de forme (offre : un jour, ni moment ni
   personne ; heures seulement avec « Heures précises » ; retrait et « Rendue » complets) ;
   sortes de notification et colonne `meeting` (R2, R3, R7).
2. **Services et formulaire** : créer, modifier (version, R9), retirer, rendue / pas encore rendue ;
   journal (R11) ; alertes de chevauchement après l'enregistrement (R5) ; personnes proposées et
   refus d'un compte hors liste (D-528).
3. **Pages** : nouveau (`?jour=`, `?personne=`), fiche, modifier, retirer avec confirmation,
   rendue ; boutons « Nouveau rendez-vous » à côté de « Nouvelle intervention » (R12).
4. **Planning du bureau** : lignes des personnes d'un rendez-vous (R3), barres exactes (R4), mois
   (R5), semaine du téléphone jour par jour (R13), jour et « Qui est disponible » (R6), planning
   d'une personne (filtres existants).
5. **Urgences et « Planifier »** : journée de chaque personne, proposition d'une urgence et
   alertes de chevauchement d'une intervention tiennent compte des rendez-vous (R6).
6. **Accueils** : « Aujourd'hui », « À venir » et semaine du terrain ; « Mes rendez-vous » sur
   l'accueil du bureau pour qui y figure (R12).
7. **Offre à rendre** : « Échéances chantiers » (R8), « Offre » sur la case du mois, en tête du jour.
8. **Notifications** : ajouté, déplacé, retiré ; titre et lien lus à l'affichage selon les droits.
9. **Écrans et preuves** : CSS de la partie « Rendez-vous », E2E, captures à 390, 820 et 1 440 px
   (et 320 au pire cas), menaces TM-100 et TM-101, revue GStack.

## Revue technique GStack

`/gstack-plan-eng-review`, 22.12.2026 (session look-c), sur ce plan, research.md, data-model.md,
contracts/routes.md et quickstart.md. Portée acceptée telle quelle : une app existante, deux
migrations additives, aucun changement du serveur. Chaque choix ci-dessous est proposé par l'agent
(consigne de la session principale : choisir soi-même et noter), à valider au premier usage.

**Réalité vérifiée** : aucune classe `Meeting` ni table de rendez-vous ailleurs dans le dépôt
(rien de déjà fait) ; pas de règle de livraison propre (`.gstack/ship-policy.json` absent : une
seule PR, en brouillon, D-078) ; contrôle des migrations par `tests/test_migration_safety.py` ;
numéros libres vérifiés dans toutes les branches (interventions 0011, notifications 0011).

### Constats et choix

1. **Barres exactes** (architecture ; modifie R4). `_bars` allonge une intervention dans la place
   libre de sa ligne ; une absence garde ses demi-journées exactes. Un rendez-vous court (une
   visite d'une heure) suit la règle des absences : sa durée exacte, son libellé abrégé par « … »
   (lu en entier et dans l'infobulle), et la demi-journée libre à côté reste une case libre qui
   ouvre « Nouvelle intervention » (rang 3, D-481).
2. **Mois** (architecture ; modifie R5). `agenda.month` range les personnes prises dans « en
   intervention : … ». Les personnes d'un rendez-vous ont leur liste « en rendez-vous : … » sur la
   case, le même repère plein, et comptent parmi les personnes prises (chiffre plein du téléphone,
   D-521).
3. **Semaine du téléphone, jour par jour** (architecture ; R13). Depuis R-135 (FR-034 de la
   spécification 002, `OfficeWeek.by_day`), la semaine se lit au téléphone jour par jour. Un
   rendez-vous y paraît une fois par jour, à son heure dans l'ordre de la vue du jour, avec son
   icône, « Rendez-vous » écrit et le repère et le prénom de chacune de ses personnes ; le résumé
   d'un jour replié compte « 1 rendez-vous ». Lu sur les lignes déjà construites : aucune lecture
   de plus.
4. **Sortes de notification** (qualité ; R7). La contrainte des sortes vient de `Kind.values`.
   À la fusion du groupe, la migration renumérotée doit réécrire cette contrainte avec l'union des
   sortes des autres lots (notifications 0009 et 0010) ; `tests/notifications/test_hours.py` et
   `test_maintenance.py` créent chaque sorte et le gardent. Écrit dans la PR.
5. **Chevauchement avec L4a** (qualité). `l4a-interventions` change aussi `agenda.py`,
   `availability.py`, `extensions.py`, `views_planning.py`, `forms_planning.py`, `services.py`,
   `notifications/planning.py` et `site.css`. Toute la logique des rendez-vous va dans
   `meetings.py` ; ces fichiers ne reçoivent que des ajouts courts qui l'appellent ; la liste des
   conflits attendus va dans la PR.
6. **Guide de validation** (essais). `quickstart.md` nommait un outil du poste ; il dit
   maintenant `pytest -m e2e …`, comme les autres guides.

Performance : une lecture des rendez-vous par vue du planning, avec leurs personnes
(`prefetch_related`), jamais une par personne ; l'accueil et « Échéances chantiers » une lecture
chacun. Aucun constat de plus.

### Essais prévus

| Parcours | Essai |
|---|---|
| Noter, modifier, retirer, « Rendue » (bureau, Direction) | unitaires des services et des vues, journal, version refusée |
| Droits : technicien (les siens seulement), autre technicien, sous-traitant | balayage GET, HEAD, POST : 403 ; aucun prix ni facturation |
| Semaine : grille (tablette, bureau) et liste par jour (téléphone) | unitaires `by_day` et barres ; E2E 440, 320 (pire cas), 820, 1440 |
| Mois, jour, « Qui est disponible », urgence, « Planifier » | unitaires des listes, des plages libres et des alertes |
| Accueils du terrain et du bureau, « Échéances chantiers » | unitaires et E2E des accueils |
| Notifications (ajouté, déplacé, retiré) | unitaires : sorte, titre et lien lus selon les droits |

### Modes d'échec

Deux onglets qui enregistrent le même rendez-vous : le second est refusé (version, R9) ; une
personne désactivée après coup reste écrite sur le rendez-vous sans être notifiée ; une
notification d'un rendez-vous retiré mène à « Ce rendez-vous a été retiré », jamais à une erreur.
Chacun a son essai. Aucune lacune critique.

### Hors du lot

Validité des devis (avec bexio, plus tard), rendez-vous qui se répètent, client ou demandeur sur un
rendez-vous, rendez-vous pour un sous-traitant, tout prix.

### Ce qui existe déjà

`Absence` et ses barres exactes ; `appointments.Appointment` ; `planning.find_conflicts` ;
`availability.free_ranges` ; écouteurs inscrits des notifications du planning ; fournisseur des
« Échéances chantiers » ; `OfficeWeek.by_day` (R-135).

Voix extérieure : indisponible (Codex absent ; le second avis natif demande un sous-agent, déjà
employé dans cette session, une seule par session). Une seule voie de travail, dans l'ordre des
tranches.

### Bilan

- Étape 0 : portée acceptée telle quelle.
- Architecture : 3 constats. Qualité : 2. Essais : 1 lacune. Performance : 0.
- Hors du lot et existant : écrits. Modes d'échec : 0 lacune critique.
- Décisions en suspens : 0 (choix de l'agent, à valider au premier usage).
- Voix extérieure : indisponible. Parallélisme : 1 voie, séquentielle.

## Complexité

Aucune exception à la constitution.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | — | — |
| Outside Review | aucun (Codex absent ; second avis natif sans sous-agent disponible) | Independent 2nd opinion | 0 | unavailable | — |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN | 6 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | — | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** aucun fournisseur ; phase « voix extérieure » indisponible (Codex non installé, le repli natif demande un sous-agent déjà employé dans cette session) ; aucun constat.
- **VERDICT:** Eng Review : six constats, tous tranchés et reportés dans ce plan, research.md (R4, R5, R13) et quickstart.md ; aucun ouvert. eng review required

NO UNRESOLVED DECISIONS

