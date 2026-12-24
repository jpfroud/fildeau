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
        from apps.accounts import open_work
        from apps.core import working_hours
        from apps.interventions import timekeeping
        from apps.staff import hours
        from apps.worksites import hours as worksite_hours

        from .days import saved_since
        from .open_work import corrections, weeks
        from .provider import CARDS, KEEPER
        from .sites import PROVIDER

        timekeeping.register(KEEPER)
        hours.register(CARDS)
        worksite_hours.register(PROVIDER)
        # Semaines à valider avant un départ (lot L6, D-540).
        open_work.register(open_work.WEEKS, weeks)
        open_work.register(open_work.CORRECTIONS, corrections)  # recette R48-3
        # « Heures suivies depuis le » ne cache jamais une journée notée (recette P50-1, D-788).
        working_hours.register_first_day(saved_since)
