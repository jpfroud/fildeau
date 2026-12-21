# Quickstart : Tableaux, statistiques et reprise des fichiers Excel (lot F15)

Vérification locale avec des données fictives seulement, jamais sur le dev partagé ni avec un fichier du client. Le kit de recette sert la même chose à un navigateur : `.local/recette-look/outils-f15/` (copie de `outils-f7`) avec `FILDEAU_REPO` sur ce dossier, port 8806.

Adresses : [contracts/routes.md](contracts/routes.md). Données et règles : [data-model.md](data-model.md). Choix techniques : [research.md](research.md).

1. **Base.** Sur une base locale jetable :
   - `uv run python manage.py migrate` ;
   - `uv run python manage.py makemigrations --check --dry-run` ne trouve rien : le lot n'a aucune migration ;
   - `uv run pytest tests/test_migration_safety.py tests/test_data_intact.py` passe.
2. **Données fictives.** `seed_demo`, `seed_demo_planning`, `seed_demo_staff`, `seed_demo_worksites`, `seed_demo_hours`, puis `seed_volume` pour le volume de SC-007 (5 000 interventions, 500 chantiers).
3. **Chantiers** (US1), Bureau, 1280 × 800 : « Tableaux » dans le menu ; le tableau montre, pour un chantier fictif, les mêmes devis, acomptes, reste à facturer, budget d'heures et heures que sa fiche ; « En retard » ne garde que les chantiers en retard ; tri par « Reste à facturer » décroissant, puis export .xlsx : mêmes lignes, même ordre, montants en nombres ; aucune colonne « Rentabilité », ni à l'écran ni dans le fichier. Direction : la colonne « Rentabilité » s'ajoute, à l'écran et dans le fichier.
4. **Sans bon reçu** (US2) : une intervention fictive sans bon depuis 12 jours y figure (« 12 jours ») ; « Plus de 7 jours » la garde ; un bon joint depuis sa fiche la fait sortir ; une intervention annulée n'y figure jamais.
5. **Heures par mois** (US3) : novembre, puis décembre : les totaux par personne et le total général changent ; « 3 semaines validées sur 4 » pour une personne dont une semaine n'est pas validée.
6. **À facturer et entretiens** (US4) : mêmes éléments que la page « À facturer » ; entretiens à 10, 40 et 100 jours : « 60 prochains jours » en garde deux, triés par échéance.
7. **Statistiques** (US5), Direction : 5 demandes en octobre et 8 en novembre : barres « 5 » et « 8 », et le tableau des chiffres le répète ; page imprimée en niveaux de gris : lisible ; lecteur d'écran : titre, description et tableau lus ; sans coût horaire : « Coût horaire pas encore réglé ». Bureau et technicien : 403.
8. **Import** (US6), Direction, avec les fichiers fictifs écrits par l'aide `tests/tables/files.py` (dans `.local/recette-look/`, jamais dans Git) :
   - modèle .xlsx des articles téléchargé, rempli de 20 articles dont deux lignes fausses (quantité « abc », famille vide) : l'aperçu nomme les lignes 7 et 15, la colonne et la raison ; aucun bouton « Importer » ;
   - fichier corrigé : « 20 à créer » ; « Importer » : 20 articles avec leur stock de départ, le résumé le dit, le journal note l'import sans contenu ;
   - même fichier renvoyé : « 20 déjà présents », l'import n'ajoute rien ;
   - un autre fichier choisi après l'aperçu : refusé (« le fichier a changé depuis la vérification ») ;
   - mêmes essais pour le répertoire et les chantiers, en CSV « ; » en Windows-1252 et en CSV « , » en UTF-8 ;
   - Bureau et technicien : 403 sur chaque adresse de l'import.
9. **Tests.**
   - `uv run pytest tests/tables tests/core tests/test_boundaries.py tests/test_access_inventory.py tests/test_migration_safety.py tests/test_data_intact.py`, puis la suite complète avec la couverture ;
   - `uv run pytest tests/e2e/test_tables.py`, en polices de la CI (`e2e-run.sh` du kit) ;
   - `uv run ruff check .`, `uv run ruff format --check .`, puis Bandit avec la commande de la CI.
10. **Look.** Planches côte à côte du kit, regardées avant d'en parler : statistiques à côté de la maquette 03 du tableau de bord ; un tableau au bureau et au téléphone (375 px, le tableau défile dans son cadre, la page jamais) ; l'aperçu d'import avec des erreurs ; pire cas fixe à 320 px en polices de la CI.
