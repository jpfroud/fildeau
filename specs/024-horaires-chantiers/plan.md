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
- texte vers l'appareil : type et numéro seulement ; cloche : numéro, libellé, dates et moment des étapes, sans nom de chantier, adresse, nom ni prix (D-095, D-495) ;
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
├── appointments.py      # validation du créneau extraite (slot_errors), partagée avec l'étape
├── sites.py             # SiteSpan : moment, minutes, texte ; StepMoment (règle du jour)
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
├── interventions/       # test_step_moment_planning.py, test_availability.py, test_planning_sites.py
├── worksites/           # test_step_moment.py, test_crew_notify.py, test_views_steps.py
├── timesheets/          # test_sites_moment.py
├── notifications/       # test_crews.py, test_push.py (textes)
├── test_boundaries.py   # porte WORKSITE_DOORS
└── e2e/                 # test_step_moment.py ; libellés de test_worksites.py
```

**Structure Decision**: monolithe Django existant. Le moment vit dans `apps/worksites` (propriétaire des étapes) ; ses règles par jour vivent dans `apps/interventions` (planning, qui lit les étapes par son registre) parce que le planning, la disponibilité, l'accueil du terrain et les heures en ont besoin sans importer les chantiers ; les messages vivent dans `apps/notifications`, inscrite à la porte des chantiers.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Enregistrement (contexte) qui regroupe les changements de plusieurs services avant l'envoi | « Nouveau chantier » crée le chantier puis chaque étape proposée avec l'équipe par défaut : un message par service donnerait un message par étape à chaque personne (FR-016 en demande un seul) | Un auditeur appelé par chaque service ne peut pas regrouper ; le signal `team_changed` n'a ni l'état d'avant ni les dates (il n'est pas envoyé pour des dates seules) |

## Revue technique GStack

À faire (`/gstack-plan-eng-review`) ; ses conclusions seront consignées ici.
