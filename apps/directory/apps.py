from django.apps import AppConfig


class DirectoryConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.directory"
    label = "directory"
    verbose_name = "Répertoire"

    def ready(self):
        # Groupes du répertoire dans la recherche globale (lot F8 ; entreprises : R09-8).
        from apps.core import search

        from .closest import closest
        from .search import BuildingSearch, CompanySearch, PersonSearch, RequesterSearch

        search.register("immeubles", BuildingSearch())
        search.register("demandeurs", RequesterSearch())
        search.register("personnes", PersonSearch())
        search.register("entreprises", CompanySearch())
        search.register_closest(closest)

    def purge_expired(self) -> str:
        """Crochet du passage de la nuit (apps/core/management/commands/purge_expired.py) : rien
        n'est effacé ici, les clés d'avant D-895 sont recalculées."""
        from .services import renew_keys

        return renew_keys()
