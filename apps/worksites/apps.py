from django.apps import AppConfig


class WorksitesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.worksites"
    label = "worksites"
    verbose_name = "Chantiers"

    def ready(self):
        # Le planning, l'accueil, le tableau de bord et « À facturer » lisent les chantiers sans
        # importer cette app (tests/test_boundaries.py, D-225) : elle s'y inscrit au démarrage.
        from apps.accounts import open_work
        from apps.core import search
        from apps.directory import history
        from apps.interventions import sites

        from .open_work import default_teams, managed, steps
        from .places import building_worksites, requester_worksites
        from .provider import PROVIDER
        from .search import WorksiteSearch

        sites.register(PROVIDER)
        # Ses chantiers sur la fiche d'un immeuble du répertoire (lot L5, D-490) et sur celle
        # d'un client ou d'une régie (C-G7).
        history.register(building_worksites)
        history.register_requester(requester_worksites)
        # Groupe « Chantiers » de la recherche globale (lot F8, R6).
        search.register("chantiers", WorksiteSearch())
        # Étapes et chantiers encore au nom d'une personne qui part (lot L6, D-540).
        open_work.register(open_work.STEPS, steps)
        open_work.register(open_work.MANAGED, managed)
        open_work.register(open_work.TEAMS, default_teams)
        # Les encadrés de la fiche (``boxes``) sont inscrits par les apps du dessus (lot F8).

    def purge_expired(self) -> str:
        """Crochet de la purge de nuit : fichiers de chantiers restés sans ligne (D-907)."""
        from . import leftovers

        return leftovers.purge()
