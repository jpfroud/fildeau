import os
import secrets

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts import two_factor
from apps.accounts.models import Role, User
from apps.core.guards import refuse_if_protected

DEMO_ACCOUNTS = [
    ("direction.demo", Role.DIRECTION, "Direction"),
    ("bureau.demo", Role.BUREAU, "Bureau"),
    ("technicien.demo", Role.TECHNICIEN, "Technicien"),
    # Second intervenant : une intervention à deux se planifie dans les tests E2E (CA-3).
    ("technicien2.demo", Role.TECHNICIEN, "Technicien 2"),
]

# Préproduction (spec 013, T019) : second facteur des comptes fictifs du bureau, avec les
# secrets de config/demo.env, pour les parcours essentiels. Sans eux : mot de passe seul.
TOTP_VARIABLES = {
    "direction.demo": "FILDEAU_DEMO_TOTP_DIRECTION",
    "bureau.demo": "FILDEAU_DEMO_TOTP_BUREAU",
}


def totp_secrets() -> dict[str, str]:
    """Secrets donnés, contrôlés avant tout changement ; jamais recopiés dans un message."""
    found = {}
    for username, name in TOTP_VARIABLES.items():
        value = os.environ.get(name, "")
        if not value:
            continue
        secret = two_factor.demo_secret(value)
        if secret is None:
            raise CommandError(
                f"{name} : secret en base 32 attendu, d'au moins 26 caractères "
                "(lettres de A à Z, chiffres de 2 à 7)."
            )
        found[username] = secret
    return found


class Command(BaseCommand):
    help = (
        "Crée des comptes fictifs pour le poste local et les tests E2E. "
        "Refusé sur un environnement qui contient des données réelles."
    )

    def handle(self, *args, **options):
        refuse_if_protected("le chargement de données de démonstration (seed_demo)")
        totp = totp_secrets()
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
                if username in totp:
                    two_factor.enroll_demo(user, totp[username])
        self.stdout.write("Comptes fictifs prêts : " + ", ".join(u for u, _, _ in DEMO_ACCOUNTS))
        if totp:
            self.stdout.write("Second facteur fictif actif : " + ", ".join(totp))
        if not os.environ.get("FILDEAU_DEMO_PASSWORD"):
            self.stdout.write(f"Mot de passe fictif commun : {password}")
