from django.apps import AppConfig


class TablesConfig(AppConfig):
    """Rubrique « Tableaux » (lot F15, spec 021) : tableaux du bureau, statistiques de la
    Direction et reprise des fichiers Excel. Elle lit les chantiers, les interventions, les heures,
    les entretiens, le répertoire et le dépôt, et crée par leurs fonctions ; aucune app ne
    l'importe (tests/test_boundaries.py, D-345). Elle n'a aucune table à elle."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.tables"
    verbose_name = "Tableaux"
