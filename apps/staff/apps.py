from django.apps import AppConfig


class StaffConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.staff"
    label = "staff"
    verbose_name = "Employés"

    def ready(self):
        # Le planning (002) lit les jours fermés et protège l'absence d'un congé accepté sans
        # importer cette app (tests/test_boundaries.py) : elle s'y inscrit au démarrage.
        from apps.interventions import absences, closures, schedules

        from . import signals  # noqa: F401  (une fiche pour chaque compte créé)
        from .holidays import closed_days
        from .leave import removal_guard
        from .schedules import half_days

        closures.register(closed_days)
        absences.register_removal_guard(removal_guard)
        # Jours de travail des temps partiels (lot F6, D-268) : lus par le planning du jour.
        schedules.register(half_days)

    def purge_expired(self) -> str:
        """Conservation (D-075, D-186) : appelée chaque nuit par la commande purge_expired.
        Rend la ligne du compte rendu (vide : rien à dire)."""
        from .purge import purge

        return purge()
