from django.apps import AppConfig


class InterventionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.interventions"
    label = "interventions"
    verbose_name = "Interventions"

    def ready(self):
        # Le répertoire affiche l'historique des demandes sans dépendre de cette app. L'état du
        # jour de la page « Employés » est calculé par l'app des employés (lot F4, revue R1).
        from apps.core import search
        from apps.directory import history

        from .history import place_history, requester_history
        from .search import InterventionSearch

        # Après les entretiens, les documents et les chantiers (A-G3) : jusqu'à vingt cartes.
        history.register(place_history, last=True)
        # Ses interventions sur la fiche d'un demandeur (lot L5, D-490).
        history.register_requester(requester_history)
        # Groupe « Interventions » de la recherche globale (lot F8, R6).
        search.register("interventions", InterventionSearch())
