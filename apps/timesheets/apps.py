from django.apps import AppConfig


class TimesheetsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.timesheets"
    label = "timesheets"
    verbose_name = "Heures"

    def ready(self):
        # Le planning (garde des semaines validées, compteur de l'accueil), les chantiers (total
        # des heures) et les employés (carte du mois) lisent les heures sans importer cette app
        # (tests/test_boundaries.py, D-265) : elle s'y inscrit au démarrage.
        from apps.interventions import timekeeping
        from apps.staff import hours
        from apps.worksites import hours as worksite_hours

        from .provider import CARDS, KEEPER
        from .sites import PROVIDER

        timekeeping.register(KEEPER)
        hours.register(CARDS)
        worksite_hours.register(PROVIDER)
