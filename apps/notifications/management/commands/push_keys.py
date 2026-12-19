"""Clés des notifications web (spec 004, D-211 ; contracts/routes.md « push_keys »).

Sans option : crée une paire P-256 (VAPID, RFC 8292) et l'écrit sur la sortie standard, deux
lignes ``NOM=valeur``, pour ``fildeau push-setup`` seulement : il la lit par un tube et
l'écrit dans un fichier privé du serveur. Jamais dans Git, jamais affichée, jamais au journal.
Ne lit ni n'écrit la base.

``--check`` : dit seulement si l'environnement de ce conteneur a une paire valide, sans rien
en montrer (``RESULT push keys ok|missing|invalid``) ; code de sortie 1 sans paire valide.
"""

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.notifications import webpush

# Noms des réglages lus par l'application (config/settings.py), dans l'ordre de la sortie.
NAMES = ("FILDEAU_PUSH_PUBLIC_KEY", "FILDEAU_PUSH_PRIVATE_KEY")


def state() -> str:
    public = settings.FILDEAU_PUSH_PUBLIC_KEY.strip()
    private = settings.FILDEAU_PUSH_PRIVATE_KEY.strip()
    if not (public or private):
        return "missing"
    return "ok" if webpush.pair_is_valid(public, private) else "invalid"


class Command(BaseCommand):
    help = (
        "Crée une paire de clés des notifications web et l'écrit sur la sortie, pour "
        "« fildeau push-setup » seulement. --check : dit si l'environnement en a une paire "
        "valide, sans l'afficher."
    )
    # Rien d'autre que les deux lignes sur la sortie : aucun contrôle du projet, aucune base.
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument(
            "--check", action="store_true", help="contrôle seulement, sans afficher les clés"
        )

    def handle(self, *args, **options):
        if options["check"]:
            found = state()
            self.stdout.write(f"RESULT push keys {found}")
            if found != "ok":
                raise SystemExit(1)
            return
        values = webpush.new_pair()
        self.stdout.write(
            "\n".join(f"{name}={value}" for name, value in zip(NAMES, values, strict=True))
        )
