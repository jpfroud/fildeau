# Quickstart : Suivi financier des chantiers (lot F7)

Vérification locale avec des données fictives seulement, jamais sur le dev partagé. Le kit de recette du lot sert la même chose à un navigateur : `.local/recette-look/outils-f7/`, port 8805, conteneurs `fildeau-f7-*` ; planches dans `.local/recette-look/planches-f7/`.

Adresses : [contracts/routes.md](contracts/routes.md). Données et règles : [data-model.md](data-model.md). Calculs et arrondis : [research.md](research.md) R4.

1. **Base et migrations.** Sur une base locale jetable :
   - `uv run python manage.py migrate` ;
   - `uv run python manage.py makemigrations --check --dry-run` ne trouve rien ;
   - `uv run pytest tests/test_migration_safety.py tests/test_data_intact.py` passe : `worksites/0002` ne fait qu'ajouter.
2. **Données fictives.** `seed_demo`, `seed_demo_planning`, `seed_demo_staff`, `seed_demo_worksites` (avec ses travaux supplémentaires, acomptes, budget et coût horaire fictifs), puis `seed_demo_hours`. Relancées, les commandes ne dupliquent rien ; sur une base protégée, elles refusent.
3. **Travail supplémentaire au téléphone** (US1, 390 × 844). Un technicien de l'équipe d'un chantier en cours :
   - la fiche montre trois tuiles : « Ajouter des photos », « Observation / Remarque », « Travaux supplémentaires » ;
   - il note « Remplacement d'une vanne d'arrêt », étape 2, deux photos : le travail apparaît dans « Travaux supplémentaires (1) » de l'onglet « Étapes », avec son nom, la date, l'étape et les vignettes ; un collègue de l'équipe le voit aussi ;
   - aucune page qu'il ouvre ne contient « À classer », « À facturer », « Non facturable », « Acompte », « Budget », « Rentabilité », « CHF » ;
   - un technicien hors de l'équipe : l'adresse du formulaire lui répond 404.
4. **Classement** (US2), au bureau (1280 × 800) : le même travail porte « À classer » ; « À facturer », puis « Non facturable », puis « À facturer » : l'historique du chantier montre les trois gestes ; le technicien ne voit toujours aucun état. Envoyée par le technicien, l'adresse de classement répond 403.
5. **Acomptes** (US4) : devis CHF 12 000,00 ; acomptes « 3'000 » le 01.12 et « 2 500,00 » le 08.12 : total CHF 5 500,00, reste à facturer CHF 6 500,00 ; retirer le second : total CHF 3 000,00, l'historique garde l'ajout et le retrait. « 0 », « -5 », « 12.345 », « 1.000,50 » et une date de demain sont refusés avec un message.
6. **Budget** (US5) : « Modifier la fiche », budget 80 h ; avec 96 h 30 au chantier : « 96 h 30 sur 80 h » et « Dépassé de 16 h 30 » (mots, icône, couleur) ; sans budget : aucune ligne.
7. **Rentabilité** (US6) : Direction, Paramètres → « Coût horaire » : CHF 65,00 ; la fiche du chantier (devis CHF 12 000,00, 96 h 30) montre main-d'œuvre CHF 6 272,50, rentabilité CHF 5 727,50, 47,7 % du devis, et la mention des semaines pas encore validées. En Bureau : ni la rentabilité, ni le coût horaire sur la fiche ; `/reglages/cout-horaire/` répond 403.
8. **Fin du chantier** (US3) : terminer la dernière étape ; « À facturer » (`/a-facturer/`) montre le chantier avec « 1 travail supplémentaire à facturer » et le lien « Récapitulatif » ; le récapitulatif liste le travail avec ses photos, les acomptes et le reste à facturer, jamais la rentabilité ; « Imprimer » donne une page claire sans menu. Avant la fin, l'adresse du récapitulatif ramène à la fiche avec un message.
9. **Après la facture** (D-331, D-673) : référence de facture saisie ; un travail « À facturer » se lit « Compris dans la facture … » et ne se reclasse plus, ajouter un acompte est refusé avec le message ; le technicien note encore un travail : au bureau, « À décider » et « Noté après la facture », classé en un geste, et le chantier reste dans « À facturer » (« Travaux pas compris dans la facture ») tant qu'il y a quelque chose à facturer ; effacer la référence remet le chantier dans « À facturer » ; la même référence remise garde sa date.
10. **Tests.**
    - `uv run pytest tests/worksites tests/timesheets tests/interventions tests/core tests/test_boundaries.py tests/test_access_inventory.py tests/test_migration_safety.py tests/test_data_intact.py`, puis la suite complète avec la couverture (seuil 85 %) ;
    - `uv run pytest tests/e2e/test_finance.py`, en polices de la CI (`e2e-run.sh` du kit) ;
    - `uv run ruff check .`, `uv run ruff format --check .`, puis Bandit avec la commande de la CI.
11. **Look.** Planches côte à côte du kit, regardées avant d'en parler : s1-10 (rangée d'actions de la fiche au téléphone, technicien et bureau) ; formulaire d'un travail supplémentaire, carte « Suivi financier », récapitulatif, onglet « Coût horaire », ligne de « À facturer » au style des écrans déjà faits. À 320 px, aucune page ne défile de côté, même avec une description, une référence et un nom au pire cas.
