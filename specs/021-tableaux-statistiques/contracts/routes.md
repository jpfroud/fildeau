# Contrat des adresses : Tableaux, statistiques et reprise des fichiers Excel (lot F15)

Application `tables` (`app_name = "tables"`), sous `/tableaux/` (`apps/tables/urls.py`, inclus dans `config/urls.py`).

Règles communes :

- chaque vue déclare sa politique (`apps.core.policies`) ; l'inventaire (`tests/test_access_inventory.py`) le vérifie ;
- anonyme : 302 vers `/connexion/?next=…` ;
- politique refusée : 403, sans aucune donnée (technicien sur toute adresse du lot ; Bureau sur les statistiques et l'import) ;
- filtres, tri et page dans l'adresse (`GET`), lus par un formulaire : valeur inconnue ignorée, jamais d'erreur 500 ; une colonne que le rôle ne voit pas ne peut servir ni au tri ni au filtre (ignorée, comme absente) ;
- export : mêmes paramètres que la page, mêmes colonnes que le rôle voit ; plus de 10 000 lignes : retour à la page avec un message, aucun fichier (D-341) ; noté au journal (`export.table`).

| Méthode | Adresse | Nom | Politique | Rôle |
|---|---|---|---|---|
| GET | `/tableaux/` | `tables:index` | office | redirige vers le premier tableau, « Chantiers » |
| GET | `/tableaux/chantiers/` | `tables:worksites` | office | US1 ; filtres : état (en cours par défaut ; annulés seulement sur demande), responsable, en retard, reste à facturer, recherche ; colonne « Rentabilité » pour la Direction seulement |
| GET | `/tableaux/sans-bon/` | `tables:no_order` | office | US2 ; interventions non annulées sans bon de travail joint ; filtres : depuis plus de 7, 14 ou 30 jours, état, recherche |
| GET | `/tableaux/heures/` | `tables:hours` | office | US3 ; `?mois=AAAA-MM` (mois en cours par défaut ; mois futur ou mal écrit : mois en cours) ; recherche d'une personne ; une ligne par personne et un total |
| GET | `/tableaux/a-facturer/` | `tables:to_invoice` | office | US4 ; mêmes éléments que « À facturer » ; filtres : type (intervention, chantier), recherche |
| GET | `/tableaux/entretiens/` | `tables:maintenance` | office | US4 ; prochaines échéances des entretiens actifs ; filtres : 30, 60 (par défaut) ou 90 jours, recherche |
| GET | `/tableaux/<table>/export/<format>/` | `tables:export` | office | `<table>` parmi `chantiers`, `sans-bon`, `heures`, `a-facturer`, `entretiens` ; `<format>` : `xlsx` ou `csv` ; autre valeur : 404 |
| GET | `/tableaux/statistiques/` | `tables:stats` | direction | US5 ; `?periode=12-mois` (par défaut) ou `?periode=<année>` (année passée ou en cours) |
| GET | `/tableaux/import/` | `tables:import` | direction | US6 ; choix de la sorte (répertoire, chantiers, articles du dépôt, interventions sans bon ; `sorte` la choisit d'avance), limites annoncées, modèles à télécharger ; demandée par HTMX (un autre fichier ou une autre sorte), la seule zone du résultat, avec « Vérifier » (D-736) |
| GET | `/tableaux/import/modele/<sorte>.<format>` | `tables:import_template` | direction | `<sorte>` : `repertoire`, `chantiers`, `articles`, `interventions` ; `<format>` : `xlsx` ou `csv` ; colonnes, une ligne d'exemple fictive, consignes (feuille ou lignes de commentaire) |
| POST | `/tableaux/import/verifier/` | `tables:import_check` | direction | sorte et fichier ; réponse : la zone du résultat (HTMX), et la tuile du fichier vide s'il est à choisir de nouveau, ou la page entière (sans JavaScript) ; nombres à créer et déjà présents, colonnes non reprises, erreurs ligne par ligne avec la personne et la valeur lue, coupée et échappée (D-734) ; sans erreur, les cinq premières lignes telles qu'elles seront enregistrées (D-733), le jeton signé et le bouton « Importer » ; n'écrit rien |
| POST | `/tableaux/import/importer/` | `tables:import_run` | direction | sorte, fichier et jeton ; jeton absent, faux, expiré (2 heures), d'un autre compte, d'une autre sorte ou d'un autre fichier : rien n'est importé, retour à l'aperçu avec le message ; une erreur trouvée : rien n'est importé, aperçu avec les erreurs ; sinon tout est créé d'un coup, noté au journal, puis redirection (`HX-Redirect` pour HTMX) vers la page d'import avec le résumé en message (« 20 articles créés, 0 déjà présents. Voir les articles créés ») |

## Adresses existantes touchées

| Adresse | Nom | Changement |
|---|---|---|
| Menu du bureau | rubriques (`apps/core/sections.py`) | rubrique « Tableaux » (`tables:index`), Bureau et Direction ; jamais au terrain |
| « À facturer » | `billing:to_invoice` | inchangé ; le tableau « À facturer » lit les mêmes fournisseurs |

Aucune adresse du terrain n'est touchée.
