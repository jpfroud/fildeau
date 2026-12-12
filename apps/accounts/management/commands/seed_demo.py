import os
import secrets

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import Role, User
from apps.core.guards import refuse_if_protected

DEMO_ACCOUNTS = [
    ("direction.demo", Role.DIRECTION, "Direction"),
    ("bureau.demo", Role.BUREAU, "Bureau"),
    ("technicien.demo", Role.TECHNICIEN, "Technicien"),
    # Second intervenant : une intervention à deux se planifie dans les tests E2E (CA-3).
    ("technicien2.demo", Role.TECHNICIEN, "Technicien 2"),
]


class Command(BaseCommand):
    help = (
        "Crée des comptes fictifs pour le poste local et les tests E2E. "
        "Refusé sur un environnement qui contient des données réelles."
    )

    def handle(self, *args, **options):
        refuse_if_protected("le chargement de données de démonstration (seed_demo)")
        # Mot de passe fictif commun : fixé par FILDEAU_DEMO_PASSWORD (E2E) ou tiré au hasard.
        password = os.environ.get("FILDEAU_DEMO_PASSWORD") or secrets.token_urlsafe(12)
        with transaction.atomic():
            for username, role, last_name in DEMO_ACCOUNTS:
                user, _ = User.objects.get_or_create(
                    username=username,
                    defaults={"role": role, "first_name": "Démo", "last_name": last_name},
                )
                user.role = role
                user.is_field_worker = role == Role.TECHNICIEN
                user.must_change_password = False
                user.is_active = True
                user.set_password(password)
                user.save()
        self.stdout.write("Comptes fictifs prêts : " + ", ".join(u for u, _, _ in DEMO_ACCOUNTS))
        if not os.environ.get("FILDEAU_DEMO_PASSWORD"):
            self.stdout.write(f"Mot de passe fictif commun : {password}")
