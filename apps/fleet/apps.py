from django.apps import AppConfig


class FleetConfig(AppConfig):
    """Rubrique « Géolocalisation » (lot F12, spec 019) : carte du jour, véhicules et positions
    des traceurs. Elle lit les interventions, les immeubles et les chantiers ; aucune app du
    dessous ne l'importe, et les notifications ne lisent que sa porte ``apps.fleet.deadlines``
    (tests/test_boundaries.py, D-319). Elle seule écrit ses tables."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.fleet"
    verbose_name = "Géolocalisation"
