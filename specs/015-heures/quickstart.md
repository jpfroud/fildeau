# Quickstart: Heures

Vérification locale avec des données fictives seulement, jamais sur le dev partagé. Le kit de recette du lot sert la même chose à un navigateur : `.local/recette-look/outils-f6/`, port 8800, conteneurs `fildeau-f6-*`.

1. **Base et migrations.** Sur une base locale jetable :
   - `uv run python manage.py migrate` ;
   - `uv run python manage.py makemigrations --check --dry-run` ne trouve rien ;
   - `uv run pytest tests/test_migration_safety.py tests/test_data_intact.py` passe. Les migrations `interventions/0010`, `staff/0002`, `timesheets/0001` et `notifications/0006` (régénérées après celles du lot F14, revue technique constat 1.4) sont compatibles avec la version en service.
2. **Données fictives.** `seed_demo`, `seed_demo_planning`, `seed_demo_staff`, `seed_demo_worksites`, puis `seed_demo_hours` (research.md R11). Relancée, la commande ne duplique rien ; sur une base protégée, elle refuse.
3. **Semaine fictive** (SC-001). Bureau → `/heures/?semaine=<lundi de la semaine fictive>` : le technicien de démonstration a 8 h, 8 h, 11 h, « Congé », « Férié · … », total 27 h, en plus 3 h.
   - Sa fiche `/heures/<id>/` montre les interventions du mardi et du mercredi.
   - La fiche du chantier montre 22 h 30 pour lui.
4. **Validation** (US2), en Direction :
   - « Valider » sur sa ligne : « Validée le … par … ».
   - Le technicien, puis le Bureau, essaient d'ajouter des heures ce jour-là, au terrain (`/mes-interventions/<n°>/heures/`) puis au bureau (`/interventions/<n°>/heures/`) : refusé, rien ne change.
   - « Rouvrir », correction, « Valider » de nouveau.
   - La fiche des heures montre l'historique de la semaine : la validation, la réouverture et la nouvelle validation, qui et quand. Le journal de l'intervention (`/interventions/<n°>/journal/`) montre la correction des heures.
5. **Durée comptée** (US3). Bureau, page des heures d'un dépannage : « Durée comptée » 2 h 30.
   - La fiche et « À facturer » (`/a-facturer/`) montrent 2 h 30 et, avec 3 h 15 saisies, « Dépassement 45 min ».
   - Le technicien de ce dépannage (téléphone, 390 × 844) ne voit aucun de ces mots. `/a-facturer/` lui répond 403.
6. **Chronomètre commun.** Deux techniciens affectés.
   - Le premier « Démarre ».
   - Le second voit « Démarrée par … à … », sans « Démarrer ». Il appuie sur « Terminer » : les deux sont cochés.
   - Il enregistre : deux lignes aux mêmes heures, chronomètre arrêté.
   - Un « Terminer » envoyé ensuite par le premier est refusé avec le message.
   - Un chronomètre démarré par erreur s'arrête sans heures depuis la page « Terminer », ou par le bureau depuis sa fiche : rien n'est enregistré, le journal le dit.
7. **Heures supplémentaires et demandes** (US4, US5). Le technicien, dans « Mes heures » :
   - note 1 h 30 hier pour son chantier : son jour et le chantier comptent 1 h 30 de plus ;
   - demande une correction : chaque compte de la Direction a une notification « Demande de correction des heures », sans nom vers l'appareil ;
   - la Direction répond : le technicien est notifié et lit la réponse.
8. **Jours de travail** (US6). Direction, `/employes/<id>/jours-de-travail/` : « lundi à jeudi » à partir d'un lundi.
   - Ses vendredis suivants comptent 0 h.
   - `/planning/jour/?jour=<vendredi>` le montre « Ne travaille pas ».
   - `/employes/` aussi, quand ce jour est un vendredi : la liste montre l'état du jour.
9. **Export** (US8). Bureau, fiche des heures, « Excel » du mois : le fichier s'ouvre dans Excel, la première colonne a de vraies dates, les heures s'additionnent, puis vient « Total du mois ». « CSV » : mêmes lignes. Un technicien qui ouvre l'adresse reçoit 403.
10. **Tests.**
    - `uv run pytest tests/timesheets tests/interventions tests/staff tests/worksites tests/notifications tests/exports tests/core tests/test_boundaries.py tests/test_access_inventory.py tests/test_migration_safety.py tests/test_data_intact.py`, puis la suite complète.
    - `uv run pytest tests/e2e/test_timesheets.py`, en polices de la CI (`e2e-run.sh` du kit).
    - `uv run ruff check .` et `uv run ruff format --check .`, puis Bandit avec la commande de la CI.
11. **Look.** Planches côte à côte du kit, regardées avant d'en parler :
    - s1-16 : liste des employés et semaine de tous ;
    - s1-14 : fiche d'un employé et sa carte « Heures – <mois> » ;
    - s1-07 : accueil du technicien et « Heures du jour ».

    À 320 px, aucune page ne défile de côté, même avec le nom au pire cas.
