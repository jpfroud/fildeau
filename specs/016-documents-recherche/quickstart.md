# Quickstart: valider le lot F8 (documents et recherche globale)

Sur une instance locale fictive seulement (jamais le dev partagé, qui contient des données réelles). Les comptes et le mot de passe de démonstration viennent du kit local (`.local/`), jamais du dépôt.

## Prérequis

- Base PostgreSQL éphémère et environnement Python du dépôt (`uv sync --frozen`) ; comptes fictifs de `seed_demo`.
- Branche `f8-documents-recherche` ; `main` fusionnée après la PR 45 (chantiers).

## Tests automatiques

```text
pytest -m "not e2e" tests/documents tests/core/test_search.py tests/test_boundaries.py tests/test_access_inventory.py tests/test_migration_safety.py tests/test_data_intact.py
pytest -m "not e2e"
pytest -m e2e tests/e2e/test_documents.py tests/e2e/test_search.py
```

Attendu : tout passe ; les tests de droits montrent un 404 au technicien pour chaque document « bureau seulement » ou « contient des prix », par chaque chemin (liste, fiche, fichier, recherche, nombres, encadrés) et pour les quatre sortes ; la page de recherche et la liste lisent la base un nombre fixe de fois.

## Parcours à la main (instance du kit, port 8801)

1. Bureau, grand écran : tableau de bord → troisième tuile « Documents récents » et bloc du même nom (comme s1-13) ; pastille « n à planifier » sur « Planning ».
2. Fiche d'une intervention → « Ajouter un document » → deux PDF rangés avec l'immeuble, dont un « Contient des prix » ; une vidéo MP4 montrée à l'équipe.
3. « Documents » : vue « Documents » puis « Tous les fichiers » ; filtres « Vidéos », « 7 derniers jours » ; adresse de la page gardée.
4. Champ « Rechercher (intervention, chantier, document…) » : un numéro, une adresse sans accents, un nom de document ; « Voir tout ».
5. Technicien, téléphone (390 × 844 puis 320 px) : menu ☰ → « Documents » ; la vidéo se lit et avance ; le PDF à prix n'apparaît nulle part et son adresse directe répond 404 ; `/recherche/` répond 403.

## Mesure de la recherche (SC-001)

Sur une base locale jetable (jamais le dev partagé ; la commande refuse un environnement protégé) :

```text
python manage.py seed_volume       # données fictives de taille réelle (research.md R9)
python manage.py measure_search    # 50 recherches types : 95e centile ; liste réunie
```

Attendu : 95e centile sous une seconde ; relevé daté reporté dans `plan.md`.
