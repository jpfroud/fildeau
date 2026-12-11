from django.core.management.commands.flush import Command as FlushCommand

from apps.core.guards import refuse_if_protected


class Command(FlushCommand):
    def handle(self, **options):
        refuse_if_protected("la remise à zéro de la base (flush)")
        return super().handle(**options)
