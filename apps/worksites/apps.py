from django.apps import AppConfig


class WorksitesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.worksites"
    label = "worksites"
    verbose_name = "Chantiers"

    def ready(self):
        # Le planning, l'accueil, le tableau de bord et « À facturer » lisent les chantiers sans
        # importer cette app (tests/test_boundaries.py, D-225) : elle s'y inscrit au démarrage.
        from apps.core import search
        from apps.interventions import sites

        from .provider import PROVIDER
        from .search import WorksiteSearch

        sites.register(PROVIDER)
        # Groupe « Chantiers » de la recherche globale (lot F8, R6).
        search.register("chantiers", WorksiteSearch())
        # Les encadrés de la fiche (``boxes``) sont inscrits par les apps du dessus (lot F8).
