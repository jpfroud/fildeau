import getpass

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.forms import PASSWORDS_DIFFER
from apps.accounts.models import STAFF_ROLES, Role, User, normalize_username
from apps.core.audit import record


class Command(BaseCommand):
    help = (
        "Crée un compte (par exemple le premier compte Direction sur le serveur). "
        "Le mot de passe est saisi au terminal, jamais passé en argument."
    )

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True, help="Identifiant (minuscules).")
        # Rôles des employés seulement (lot F11, FR-005).
        parser.add_argument("--role", required=True, choices=[role.value for role in STAFF_ROLES])
        parser.add_argument("--first-name", default="", help="Prénom.")
        parser.add_argument("--last-name", default="", help="Nom.")
        parser.add_argument(
            "--provisional",
            action="store_true",
            help="Mot de passe provisoire : à changer à la première connexion, dans les 30 jours.",
        )

    def handle(self, *args, **options):
        username = normalize_username(options["username"])
        if not username:
            raise CommandError("Identifiant vide.")
        if User.objects.filter(username=username).exists():
            raise CommandError(f"Le compte « {username} » existe déjà.")
        user = User(
            username=username,
            role=options["role"],
            first_name=options["first_name"],
            last_name=options["last_name"],
            is_field_worker=options["role"] == Role.TECHNICIEN,
            must_change_password=options["provisional"],
        )
        try:
            # Mêmes contrôles que le formulaire de la Direction (caractères, longueurs, rôle).
            user.full_clean(exclude=["password"])
        except ValidationError as error:
            raise CommandError("Compte non valide : " + " ".join(error.messages)) from error
        password = self._ask_password(user)
        user.set_password(password)
        with transaction.atomic():
            user.save()
            record(
                "account.create",
                object_type="account",
                object_id=user.pk,
                new_value=f"{user.username} ({user.get_role_display()}) par commande",
            )
        self.stdout.write(self.style.SUCCESS(f"Compte « {username} » créé."))

    def _ask_password(self, user) -> str:
        for _ in range(3):
            password = getpass.getpass("Mot de passe : ")
            if password != getpass.getpass("Confirmation : "):
                self.stderr.write(PASSWORDS_DIFFER)
                continue
            try:
                password_validation.validate_password(password, user)
            except ValidationError as error:
                self.stderr.write("\n".join(error.messages))
                continue
            return password
        raise CommandError("Mot de passe non valide après 3 essais.")
