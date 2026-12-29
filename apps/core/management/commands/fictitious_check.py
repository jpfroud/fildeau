from django.core.management.base import BaseCommand, CommandError

from apps.core.guards import PROTECTED_ENV, data_protected
from apps.core.journeys import account_counts


class Command(BaseCommand):
    help = (
        "Préproduction (spec 013) : compte les comptes non fictifs (nom sans .demo), sans en "
        "nommer aucun, juste après sa remise à neuf (D-869). Code 2 s'il y en a, ou sur un "
        "environnement aux données réelles."
    )

    def handle(self, *args, **options):
        if data_protected():
            raise CommandError(
                f"Refusé : contrôle réservé à la préproduction ({PROTECTED_ENV}=1).", returncode=2
            )
        total, others = account_counts()
        self.stdout.write(f"comptes={total} non_fictifs={others}")
        if others:
            raise CommandError(
                f"{others} compte(s) non fictif(s) : la préproduction ne contient que des "
                "comptes en .demo.",
                returncode=2,
            )
