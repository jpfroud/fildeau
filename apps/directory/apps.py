from django.apps import AppConfig


class DirectoryConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.directory"
    label = "directory"
    verbose_name = "Répertoire"

    def ready(self):
        # Groupes « Immeubles », « Demandeurs » et « Personnes » de la recherche globale (lot F8).
        from apps.core import search

        from .search import BuildingSearch, PersonSearch, RequesterSearch

        search.register("immeubles", BuildingSearch())
        search.register("demandeurs", RequesterSearch())
        search.register("personnes", PersonSearch())
