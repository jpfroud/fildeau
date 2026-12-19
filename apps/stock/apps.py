from django.apps import AppConfig


class StockConfig(AppConfig):
    """Dépôt et stocks (spécification 017, lot F9) : au-dessus d'``interventions`` et de
    ``worksites``, sous ``notifications`` (tests/test_boundaries.py).

    Au démarrage, l'app s'inscrit dans les registres des apps du dessous : l'action « J'ai pris
    au dépôt » de la fiche du terrain et l'annulation d'une prise quand sa ligne est retirée
    (``apps/interventions/extensions.py``), l'encadré « Matériel pris au dépôt » de la fiche d'un
    chantier (``apps/worksites/boxes.py``) et le groupe « Dépôt » de la recherche globale
    (``apps/core/search.py``). Ses événements partent par ``apps/stock/notify.py``, sans nommer
    qui écoute.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.stock"
    verbose_name = "Dépôt"

    def ready(self):
        from . import hooks

        hooks.register()
