"""Relève de la boîte des bons (spec 009, contracts/routes.md « intake_fetch »).

Lancée toutes les 5 minutes par le minuteur du serveur (``fildeau intake-fetch``), dans un
conteneur éphémère de la version en service. La configuration vient de l'environnement de ce
seul conteneur. La sortie ne contient que des nombres et un état, jamais d'expéditeur,
d'objet, de texte ni de message du serveur ; le code de sortie dit l'état à systemd.
"""

import os

from django.core.management.base import BaseCommand

from apps.intake import mailbox


class Command(BaseCommand):
    help = (
        "Relève la boîte des bons en lecture seule (IMAP sur TLS). --check : essai de "
        "connexion seulement ; --disable : la relève est notée « pas activée »."
    )

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--check", action="store_true", help="essai de connexion, sans relève")
        mode.add_argument("--disable", action="store_true", help="relève arrêtée (intake-off)")

    def handle(self, *args, **options):
        if options["disable"]:
            mailbox.disable()
            self.stdout.write("RESULT intake off")
            return
        settings = mailbox.Settings.from_environ(os.environ)
        if settings is None:
            self.stdout.write("RESULT intake off : relève non configurée")
            raise SystemExit(mailbox.OFF)
        try:
            if options["check"]:
                outcome = mailbox.check(settings)
                line = f"RESULT intake check {outcome}"
            else:
                outcome, counts = mailbox.fetch(settings)
                line = f"RESULT intake {outcome} {counts.text()}"
        except Exception as error:  # noqa: BLE001 — jamais le texte d'une erreur : il peut citer la boîte.
            self.stdout.write(f"RESULT intake other ({type(error).__name__})")
            raise SystemExit(mailbox.OTHER) from None
        self.stdout.write(line)
        code = mailbox.EXIT_CODES.get(outcome, mailbox.OTHER)
        if code:
            raise SystemExit(code)
