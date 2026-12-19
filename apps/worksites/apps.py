from django.apps import AppConfig


class WorksitesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.worksites"
    label = "worksites"
    verbose_name = "Chantiers"

    def ready(self):
        # Le planning, l'accueil, le tableau de bord et « À facturer » lisent les chantiers sans
        # importer cette app (tests/test_boundaries.py, D-225) : elle s'y inscrit au démarrage.
        from apps.interventions import sites

        from .provider import PROVIDER

        sites.register(PROVIDER)
