from django.core.management.base import CommandError
from django.core.management.commands.migrate import Command as MigrateCommand
from django.db import connections

from apps.core.guards import PROTECTED_ENV, backwards_steps, data_protected


class Command(MigrateCommand):
    def handle(self, *args, **options):
        if data_protected() and options.get("app_label") and options.get("migration_name"):
            undone = backwards_steps(
                connections[options["database"]],
                options["app_label"],
                options["migration_name"],
            )
            if undone:
                raise CommandError(
                    "Refusé : cette commande déferait des migrations ("
                    + ", ".join(undone)
                    + f") sur un environnement aux données réelles ({PROTECTED_ENV}=1)."
                )
        return super().handle(*args, **options)
