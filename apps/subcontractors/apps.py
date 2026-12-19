from django.apps import AppConfig


class SubcontractorsConfig(AppConfig):
    """Sous-traitants (spécification 018, lot F11) : la couche du haut. Elle lit toutes les
    apps et aucune ne l'importe (tests/test_boundaries.py).

    Elle tient la liste fermée des pages ouvertes au sous-traitant et l'intergiciel qui refuse
    tout le reste (``scope.py``, D-306), son accueil, et les pages du bureau qui gèrent les
    sous-traitants.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.subcontractors"
    verbose_name = "Sous-traitants"

    def ready(self):
        from apps.directory import history

        from . import boxes

        # Bloc « Sous-traitants » de la fiche d'une entreprise du Répertoire (FR-006).
        history.register_company(boxes.company_subcontractors)
