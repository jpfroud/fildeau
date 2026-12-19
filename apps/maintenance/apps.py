from django.apps import AppConfig


class MaintenanceConfig(AppConfig):
    """Entretiens périodiques (spécification 014, lot F14) : au-dessus d'``interventions`` et de
    ``directory``, sous ``notifications`` (tests/test_boundaries.py).

    Au démarrage, l'app s'inscrit dans les registres des apps du dessous : l'encadré de la fiche
    d'une demande et les intervenants proposés au planning (``apps/interventions/extensions.py``),
    le bloc « Entretiens » de la fiche d'un lieu (``apps/directory/history.py``). Ses événements
    partent par ``apps/maintenance/notify.py``, sans nommer qui écoute.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.maintenance"
    verbose_name = "Entretiens"

    def ready(self):
        from . import boxes

        boxes.register()
