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
        from apps.chat import links as chat_links
        from apps.directory import history
        from apps.worksites import signals as worksite_signals

        from . import boxes, groups

        # Bloc « Sous-traitants » de la fiche d'une entreprise du Répertoire (FR-006).
        history.register_company(boxes.company_subcontractors)
        # Page des membres d'un groupe (R-67) : pourquoi le sous-traitant y entre et en sort seul.
        chat_links.register(groups.member_reason)
        # Groupe du chantier (R6, D-308) : il suit les étapes ; la fin annoncée s'y écrit.
        worksite_signals.team_changed.connect(
            groups.on_team_changed, dispatch_uid="subcontractors.groups.team_changed"
        )
        worksite_signals.end_announced.connect(
            groups.on_end_announced, dispatch_uid="subcontractors.groups.end_announced"
        )

    def purge_expired(self) -> str:
        """Crochet de la purge de nuit (apps/core/management/commands/purge_expired.py) :
        appareils des accès terminés (R10), puis groupes des entreprises (lot L7, D-519). Rend la
        ligne du compte rendu (vide : rien) ; une entreprise en échec : le crochet finit en échec
        après toutes les autres, sa ligne en nombres écrite au journal du serveur avant."""
        import logging

        from . import groups
        from .services import remove_ended_devices

        removed = remove_ended_devices()
        night = groups.nightly()
        lines = [
            f"Appareils des accès terminés retirés : {removed}." if removed else "",
            night.line(),
        ]
        report = " ".join(line for line in lines if line)
        if night.failed:
            logging.getLogger(__name__).error(report)
            raise RuntimeError(f"groupes des entreprises : {night.failed} en erreur")
        return report
