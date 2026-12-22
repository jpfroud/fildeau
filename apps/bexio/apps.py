from django.apps import AppConfig


class BexioConfig(AppConfig):
    """bexio (lot F13, spécification 022) : la couche du haut ; aucune app ne l'importe.

    Elle s'inscrit dans les registres des apps du dessous (« À facturer », chantiers, fiche d'un
    demandeur) et ne fait rien sans activation (``settings.BEXIO_ENABLED``).
    """

    name = "apps.bexio"
    verbose_name = "bexio"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import notes  # noqa: F401  (inscriptions dans les registres)
