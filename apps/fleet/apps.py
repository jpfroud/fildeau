from django.apps import AppConfig


class FleetConfig(AppConfig):
    """Rubrique « Géolocalisation » (lot F12, spec 019) : carte du jour, véhicules et positions
    des traceurs. Elle lit les interventions, les immeubles et les chantiers ; aucune app du
    dessous ne l'importe, et les notifications ne lisent que sa porte ``apps.fleet.deadlines``
    (tests/test_boundaries.py, D-319). Elle seule écrit ses tables."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.fleet"
    verbose_name = "Géolocalisation"

    def ready(self):
        # La recherche de l'en-tête lit les véhicules sans importer cette app : elle s'y inscrit
        # au démarrage, en dernier groupe (FR-019).
        from apps.accounts import open_work
        from apps.core import search

        from .open_work import vehicles
        from .search import VehicleSearch

        search.register("vehicules", VehicleSearch())
        # Véhicules encore au nom d'une personne qui part (lot L6, D-540).
        open_work.register(open_work.VEHICLES, vehicles)

    def purge_expired(self) -> str:
        """Crochet de l'effacement de la nuit (apps/core/management/commands/purge_expired.py,
        revue D2) : positions de plus de 30 jours et adresses converties sans usage depuis 13
        mois, en une ligne ; rien quand les deux nombres sont nuls."""
        from django.utils import timezone

        from . import geocoding, tracking

        today = timezone.localdate()
        positions = tracking.purge(today)
        addresses = geocoding.purge(today)
        if not positions and not addresses:
            return ""
        return (
            f"Géolocalisation : {positions} position(s) et {addresses} adresse(s) convertie(s) "
            "effacée(s)."
        )
