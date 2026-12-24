from django.apps import AppConfig


class IntakeConfig(AppConfig):
    """Bons reçus des régies : dépôt du bureau et relève de la boîte des bons (spec 009)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.intake"
    verbose_name = "Bons reçus"

    def ready(self):
        # Groupe « Bons reçus » de la recherche globale (lot F8, R6).
        from apps.core import search

        from .search import ReceivedOrderSearch

        search.register("bons", ReceivedOrderSearch())
        # Encadré « Bon reçu » de la fiche du bureau, avec « Détacher ce bon » (D-442).
        from . import boxes

        boxes.register()

    def purge_expired(self) -> str:
        """Crochet de la purge de nuit (apps/core/management/commands/purge_expired.py, D-177)."""
        from . import services

        return services.purge()
