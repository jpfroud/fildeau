from django.core.management.commands.loaddata import Command as LoaddataCommand

from apps.core.guards import refuse_if_protected


class Command(LoaddataCommand):
    def handle(self, *fixture_labels, **options):
        # Aucun référentiel chargeable en L0 : tout chargement est refusé sur le serveur.
        refuse_if_protected("le chargement de données (loaddata)")
        return super().handle(*fixture_labels, **options)
