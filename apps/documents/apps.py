from django.apps import AppConfig


class DocumentsConfig(AppConfig):
    """Rubrique « Documents » (lot F8, spec 016) : au-dessus des interventions et des
    chantiers ; aucune autre app ne l'importe (tests/test_boundaries.py). Elle montre ce
    qu'elle fournit par les registres des apps du dessous (recherche, fiches, tableau de bord)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.documents"
    verbose_name = "Documents"
