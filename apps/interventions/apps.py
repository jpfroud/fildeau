from django.apps import AppConfig


class InterventionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.interventions"
    label = "interventions"
    verbose_name = "Interventions"

    def ready(self):
        # Le répertoire affiche l'historique des demandes sans dépendre de cette app.
        from apps.accounts import presence
        from apps.directory import history

        from .absences import away_on
        from .history import place_history

        history.register(place_history)
        # La page « Employés » montre qui est absent aujourd'hui (D-141), de même.
        presence.register(away_on)
