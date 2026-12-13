# Quickstart: valider le planning par mois et par jour

Sur une instance locale jetable uniquement, avec des données fictives ; jamais sur le dev partagé.

## Prérequis

- Outillage du projet : image `fildeau-dev`, base PostgreSQL jetable (`docs/plans/current.md`, outillage local ; `.github/workflows/ci.yml` pour les commandes).
- Comptes fictifs de `seed_demo` (Direction, Bureau, deux techniciens).

## Tests automatiques

- Rapides : `uv run pytest -m "not e2e" tests/interventions/test_agenda.py tests/interventions/test_availability.py tests/interventions/test_colors.py tests/interventions/test_absences.py tests/interventions/test_planning_rights.py tests/core/test_working_hours.py`
- Complets : `uv run pytest -m "not e2e" --cov` (seuil de la CI), puis `uv run pytest -m e2e tests/e2e/test_planning_month.py` contre un serveur local.
- Compatibilité des migrations : `uv run pytest tests/test_migration_safety.py tests/test_data_intact.py`.

## Parcours à la main (téléphone 390×844, puis bureau 1280×800)

1. Bureau : « Planning » ouvre le mois en cours ; les jours planifiés portent des initiales en couleur ; la légende donne les noms. Mois suivant, puis « Aujourd'hui ».
2. Toucher un jour : rendez-vous triés par heure, intervenants avec couleur et nom, adresse courte, lien vers la fiche ; « heure non précisée » sur un créneau.
3. Sans horaires : bandeau « Horaires non renseignés », aucun « Disponible ».
4. Direction : « Réglages » → « Horaires » : saisir lundi à vendredi (deux plages), samedi et dimanche fermés ; une erreur (fin avant début) est refusée. Le jour affiche « Absences non confirmées » et toujours aucun « Disponible ».
5. Cocher « Les absences de l'équipe sont saisies dans Fildeau » : un intervenant occupé de 08:00 à 10:00 est « Disponible » sur le reste des plages ; un intervenant avec un créneau « matin » ne l'est pas ; un dimanche, « Hors horaires ».
6. Bureau : « Absences » → congé du 21 au 31.12 pour un intervenant planifié le 22 : alerte nommant la demande ; le mois montre le repère en pointillé ; le jour dit « Absent (congé) ». Planifier ce même intervenant le 23 : alerte d'absence. Retirer l'absence : elle disparaît ; le journal la garde.
7. Technicien : `/planning/mois/`, `/planning/jour/`, `/planning/absences/`, `/reglages/horaires/` répondent « Accès refusé » ; « Mon planning » ne parle d'aucune absence.
8. Contrôles visuels : aucun défilement horizontal, cibles de 44 px, focus visible, aucune erreur de CSP dans la console, axe sans violation.

## Résultat attendu

Tous les tests verts ; les huit points du parcours vérifiés aux deux tailles ; captures avec données fictives seulement.
