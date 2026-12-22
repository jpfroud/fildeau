# Plan : rendez-vous simples dans l'agenda et échéance d'une offre

**Branche** : `s025-rendez-vous` | **Date** : 22.12.2026 | **Spécification** : [spec.md](spec.md)

**Entrée** : spécification 025 (rangs 6 et 20 du plan des manques, demandes C5 et D30), D-523 à
D-528. Choix techniques dans [research.md](research.md) (R1 à R12), modèle dans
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
4. **Planning du bureau** : lignes des personnes d'un rendez-vous (R3), barres (R4), mois (R5),
   jour et « Qui est disponible » (R6), planning d'une personne (filtres existants).
5. **Urgences et « Planifier »** : journée de chaque personne, proposition d'une urgence et
   alertes de chevauchement d'une intervention tiennent compte des rendez-vous (R6).
6. **Accueils** : « Aujourd'hui », « À venir » et semaine du terrain ; « Mes rendez-vous » sur
   l'accueil du bureau pour qui y figure (R12).
7. **Offre à rendre** : « Échéances chantiers » (R8), « Offre » sur la case du mois, en tête du jour.
8. **Notifications** : ajouté, déplacé, retiré ; titre et lien lus à l'affichage selon les droits.
9. **Écrans et preuves** : CSS de la partie « Rendez-vous », E2E, captures à 390, 820 et 1 440 px
   (et 320 au pire cas), menaces TM-100 et TM-101, revue GStack.

## Revue technique GStack

À compléter par `/gstack-plan-eng-review` (conclusions reportées ici et dans les documents).

## Complexité

Aucune exception à la constitution.
