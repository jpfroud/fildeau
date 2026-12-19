# Quickstart: Employés, congés et jours fériés

Vérification locale avec des données fictives seulement (jamais sur le dev partagé).

1. Base locale jetable et migrations : `uv run python manage.py migrate` ; chaque compte a sa fiche (`Employee.objects.count() == User.objects.count()`).
2. Données fictives : `uv run python manage.py seed_demo`, puis `seed_demo_planning`, puis `seed_demo_staff` (fiches, canton de Genève, une fermeture, droits annuels, demandes en attente).
3. Direction : `/employes/` (recherche, ajout), une fiche, « Modifier la fiche » (couleur, photo avec accord) ; `/reglages/jours-feries/` (canton, jours travaillés, fermetures).
4. Technicien : `/profil/conges/nouvelle/` (vacances sur trois jours) ; `/conges/` répond 403.
5. Direction : `/conges/`, « Accepter » ; le planning (`/planning/jour/?jour=…`) montre l'absence « Congé » ; un jour férié montre « Fermé · nom », jamais « Disponible ».
6. Solde : droit 25 sur la fiche (tuile « Congés / Vacances ») ; pris et restant justes.
7. Conservation : durée choisie sur `/conges/` ; `uv run python manage.py purge_expired` efface ce qui est plus ancien.
8. Tests : `uv run pytest tests/staff tests/test_migration_safety.py tests/test_boundaries.py tests/test_access_inventory.py` puis la suite complète et `uv run pytest tests/e2e/test_leave.py`.
