from django.apps import AppConfig


class InterventionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.interventions"
    label = "interventions"
    verbose_name = "Interventions"

    def ready(self):
        # Le répertoire affiche l'historique des demandes sans dépendre de cette app. L'état du
        # jour de la page « Employés » est calculé par l'app des employés (lot F4, revue R1).
        from apps.directory import history

        from .history import place_history

        history.register(place_history)
