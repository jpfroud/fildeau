# Research: Planning par mois et par jour

Aucune inconnue technique bloquante : tout se fait avec la pile en place. Les choix ci-dessous sont proposés par l'agent (D-072 à D-077, `docs/project/decisions.md`).

## R1. Où mettre le mois et le jour ?

- **Decision**: nouvelles adresses `/planning/mois/` et `/planning/jour/` ; `/planning/` reste la semaine ; le menu « Planning » ouvre le mois.
- **Rationale**: les liens, signets et tests de la semaine restent valables, y compris pendant un déploiement sans interruption (une page de l'ancienne version peut encore pointer vers `/planning/`).
- **Alternatives considered**: `/planning/` devient le mois et la semaine déménage (casse les liens et les E2E) ; détection de l'appareil (fragile, contraire à la simplicité).

## R2. Couleurs : stockées ou calculées ?

- **Decision**: stockées dans une table `WorkerColor` à part, attribuées à la première lecture sous un verrou consultatif PostgreSQL.
- **Rationale**: une couleur calculée à partir de l'identifiant n'est pas unique (deux comptes séparés de 12 identifiants partagent la même) ; un rang parmi les intervenants change quand on coche ou décoche « intervient sur le terrain » (instable). Une colonne sur le compte serait écrasée par un `save()` complet d'une instance lue avant l'attribution. Une migration de données (`RunPython`) est refusée par le contrôle de compatibilité (D-071).
- **Alternatives considered**: `pk % 12` ; rang parmi les intervenants ; colonne `User.planning_color` ; choix manuel obligatoire par la Direction (contraire à « automatique par défaut »).

## R3. Palette et contraste sur le thème sombre

- **Decision**: 12 teintes claires avec texte sombre (`#0b1017`) pour les repères pleins ; les repères d'absence ont un contour en pointillé et un texte de la couleur de la personne. Un test calcule les contrastes WCAG 2.2 (luminance relative) à partir de `site.css`.
- **Rationale**: le texte sombre sur teinte claire dépasse largement 4,5:1 ; une teinte claire se détache à plus de 3:1 des fonds `--surface` (#121a24) et `--surface-2` (#1a2431). Le contour en pointillé distingue « absent » d'« occupé » sans s'appuyer sur la couleur.
- **Alternatives considered**: texte blanc sur teintes foncées (moins lisible en petit sur fond sombre) ; points de couleur sans texte (interdit : jamais la couleur seule).

## R4. Disponibilité honnête

- **Decision**: « Disponible » seulement avec les horaires du jour saisis, la confirmation de la Direction que les absences sont tenues dans Fildeau, et aucune intervention sans heure précise ce jour-là ; plages libres = horaires − interventions − absences.
- **Rationale**: consigne de JP (« ne jamais déduire une disponibilité de l'absence de rendez-vous ») ; la case à cocher rend explicite qui affirme que les absences sont à jour. Une intervention sans heure précise compte pour toute la journée (consigne du lot).
- **Alternatives considered**: « Disponible » dès que des horaires existent (suppose des absences tenues) ; jamais de « Disponible » (ne répond pas à la demande du client) ; demi-journée pour « matin » et « après-midi » (question 5 au client).

## R5. Absences : chevauchements et concurrence

- **Decision**: refus d'un chevauchement pour le même intervenant (jours et moment), vérifié sous verrou de la ligne du compte de l'intervenant.
- **Rationale**: deux personnes du bureau qui saisissent en même temps ne doivent pas créer deux absences qui se chevauchent ; le verrou de ligne suffit (une seule ligne, transaction courte), sans contrainte d'exclusion PostgreSQL ni extension `btree_gist`.
- **Alternatives considered**: contrainte `EXCLUDE` (extension et migration plus lourdes) ; fusion automatique des absences (comportement surprenant).

## R6. Horaires : forme des données

- **Decision**: une ligne par jour de la semaine, deux plages facultatives (matin, après-midi) ; aucune valeur par défaut ; booléen de confirmation des absences sur les réglages de l'entreprise.
- **Rationale**: couvre la pause de midi, le samedi éventuel et les jours plus courts, sans inventer de valeur ; sept lignes simples à valider en base.
- **Alternatives considered**: une seule plage par jour (ignore la pause de midi, donc « disponible » à midi) ; un JSON (pas de contrainte en base) ; horaires par intervenant (hors périmètre).
