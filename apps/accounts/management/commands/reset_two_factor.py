from django.core.management.base import BaseCommand, CommandError

from apps.accounts import two_factor
from apps.accounts.models import User, normalize_username


class Command(BaseCommand):
    help = (
        "Réinitialise la double authentification d'un compte et ferme ses sessions : secours "
        "quand aucune personne de la Direction ne peut le faire depuis l'application (D-166). "
        "Journalisé « commande du serveur »."
    )

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True, help="Identifiant du compte.")

    def handle(self, *args, **options):
        username = normalize_username(options["username"])
        user = User.objects.filter(username=username).first()
        if user is None:
            raise CommandError(f"Aucun compte « {username} ».")
        two_factor.reset(user, actor=None)
        self.stdout.write(
            self.style.SUCCESS(
                f"Double authentification de « {username} » réinitialisée ; sessions fermées."
            )
        )
