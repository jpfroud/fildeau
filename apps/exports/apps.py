from django.apps import AppConfig


class ExportsConfig(AppConfig):
    """Exports de L5 : tableur, CSV et rapport PDF. Dernière couche : aucune app n'en dépend."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.exports"
    label = "exports"
    verbose_name = "Exports"
