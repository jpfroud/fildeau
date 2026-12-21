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
        from apps.worksites import signals as worksite_signals

        from . import boxes, groups

        # Bloc « Sous-traitants » de la fiche d'une entreprise du Répertoire (FR-006).
        history.register_company(boxes.company_subcontractors)
        # Groupe du chantier (R6, D-308) : il suit les étapes ; la fin annoncée s'y écrit.
        worksite_signals.team_changed.connect(
            groups.on_team_changed, dispatch_uid="subcontractors.groups.team_changed"
        )
        worksite_signals.end_announced.connect(
            groups.on_end_announced, dispatch_uid="subcontractors.groups.end_announced"
        )

    def purge_expired(self) -> str:
        """Crochet de la purge de nuit (apps/core/management/commands/purge_expired.py) :
        appareils des accès terminés (R10). Rend la ligne du compte rendu (vide : rien)."""
        from .services import remove_ended_devices

        removed = remove_ended_devices()
        return f"Appareils des accès terminés retirés : {removed}." if removed else ""
