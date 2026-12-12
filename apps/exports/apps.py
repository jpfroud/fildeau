from django.apps import AppConfig


class ExportsConfig(AppConfig):
    """Exports de L5 : tableur, CSV et rapport PDF.

    Dernière couche : aucune app ne l'importe ; seuls les boutons de la vue de suivi et de la
    fiche d'une intervention nomment ses trois routes (``tests/test_boundaries.py``).
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.exports"
    label = "exports"
    verbose_name = "Exports"
