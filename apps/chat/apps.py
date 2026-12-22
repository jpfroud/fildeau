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
        from apps.accounts import open_work
        from apps.core import search

        from .open_work import discussion_groups
        from .search import ChatGroupSearch

        search.register("groupes", ChatGroupSearch())
        # Compte qui change de rôle ou qui part (lot L6, D-549) : les groupes qu'il lit encore.
        open_work.register(open_work.DISCUSSIONS, discussion_groups)
