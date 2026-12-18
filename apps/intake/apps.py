from django.apps import AppConfig


class IntakeConfig(AppConfig):
    """Bons reçus des régies : dépôt du bureau et relève de la boîte des bons (spec 009)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.intake"
    verbose_name = "Bons reçus"

    def purge_expired(self) -> str:
        """Crochet de la purge de nuit (apps/core/management/commands/purge_expired.py, D-177)."""
        from . import services

        return services.purge()
