from django.apps import AppConfig


class ChatConfig(AppConfig):
    """Groupes de discussion (spec 012) : au-dessus d'``interventions`` (chaîne des photos),
    sous ``notifications``, qui s'inscrit au démarrage dans ``apps/chat/notify.py`` (D-231).

    Aucune purge : messages et fichiers restent tant que le groupe existe (D-238).
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.chat"
    label = "chat"
    verbose_name = "Groupes de discussion"

    def ready(self):
        # Groupe « Groupes de discussion » de la recherche globale (lot F8, R6) : le nom seulement.
        from apps.core import search

        from .search import ChatGroupSearch

        search.register("groupes", ChatGroupSearch())
