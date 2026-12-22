# Quickstart: valider le moment des étapes et les messages d'équipe

Guide de validation ; données fictives seulement (« Exemple Gérance SA », « Noé Rivière », « Camille Exemple », `example.com`). Détails : [data-model.md](data-model.md), [contracts/ui.md](contracts/ui.md), [contracts/crew-notify.md](contracts/crew-notify.md).

## Prérequis

- Copie de travail du lot, base de développement locale à jour (`migrate`), données de démonstration du kit.
- Horaires de l'entreprise saisis : lundi à vendredi de 07:30 à 12:00 et de 13:00 à 16:30 ; absences de l'équipe confirmées.
- Comptes de démonstration : Direction, Bureau, un technicien (Noé Rivière), un sous-traitant (Camille Exemple).

## Essais automatiques (sur le poste : seulement ce que le lot touche ; la suite complète est celle de la CI)

```bash
pytest -p no:logging tests/worksites/test_steps.py tests/worksites/test_office_gestures.py tests/worksites/test_views_field.py tests/worksites/test_crew_notify.py tests/worksites/test_provider.py
pytest -p no:logging tests/interventions/test_step_moment_planning.py tests/interventions/test_availability.py tests/interventions/test_agenda.py tests/interventions/test_planning_sites.py tests/interventions/test_planning_views.py tests/interventions/test_week.py
pytest -p no:logging tests/interventions/test_home_phone.py tests/interventions/test_field_screens.py tests/interventions/test_field_rights.py tests/subcontractors/test_home.py tests/subcontractors/test_signals.py
pytest -p no:logging tests/timesheets
pytest -p no:logging tests/notifications tests/test_boundaries.py tests/test_migration_safety.py
```

Attendu : tout passe ; les essais existants des heures, du planning et de la disponibilité passent sans changement de valeur (SC-003) ; les nombres de requêtes des pages du planning, de l'accueil du terrain, de la fiche et de la liste des notifications sont inchangés.

## Parcours à la main (kit, navigateur)

1. **Moment** (US1) : Bureau, fiche d'un chantier, « Ajouter une étape » « Gros œuvre » du lundi au mercredi, « Matin », Noé Rivière dans l'équipe → la frise écrit « · Matin ». Modifier : « Heures précises », fin 09:00 avant début 10:00 → erreur sous « Heure de fin », rien d'enregistré. Corriger 10:00 – 15:30 → la frise écrit « · 10:00–15:30 ».
2. **Nouveau chantier** (US1, scénario 3) : deux étapes proposées, l'une « Après-midi » → le chantier et ses deux étapes sont créés avec leur moment.
3. **Semaine du bureau** (US2) : la barre de « Gros œuvre » couvre le matin de chaque jour ; l'après-midi reste libre ; à 390 px, rien ne déborde.
4. **Vue du jour** (US2, SC-002) : mardi → Noé Rivière « Sur chantier le matin : … », puis « Disponible 13:00–16:30 ». La même étape en « Toute la journée » → jamais « Disponible ».
5. **Avertissement** (US2, scénario 5) : « Planifier » un dépannage pour Noé Rivière le mardi après-midi → aucun avertissement de chantier ; le mardi matin → l'avertissement de D-275 dit « le matin ».
6. **Terrain** (US3) : Noé Rivière, un dépannage à 14:00 le même jour → l'accueil montre la carte « Matin » puis le dépannage ; aucun prix, aucune facturation, aucun nom de régie. Camille Exemple sur une étape de 13:30 à 16:00 → son accueil écrit « 13:30–16:00 » et rien d'une autre équipe.
7. **Heures** (US4) : un jour passé, étape « Matin » → le chantier reçoit 4 h 30 pour Noé Rivière ; une seconde étape « Après-midi » sur un autre chantier le même jour → 3 h 30 pour celui-ci.
8. **Messages** (US5) : le Bureau ajoute Noé Rivière à deux étapes en un enregistrement → une seule ligne dans sa cloche (« Ajout à une étape, chantier n° … : … ») et, si l'appareil est activé, « Ajout à une étape, chantier n° … » ; décaler une étape → son équipe est prévenue, pas le Bureau ; corriger une étape terminée → personne ; annuler puis réactiver le chantier → un message par geste ; aucun texte ne contient le nom du chantier, une rue, un nom ou un montant. Retirer Noé Rivière de toutes les étapes → sa ligne reste lisible, sans lien.
9. **Droits** : avec le compte du technicien, envoyer à la main le formulaire d'une étape avec un moment → 403, rien ne change.

## iPhone simulé

Workflow « iOS Safari » (branche jetable `ios-safari/…`) : accueil du technicien avec une étape « Matin », cloche, fiche du chantier ; aucun débordement.
