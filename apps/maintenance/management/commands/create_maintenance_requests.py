"""Passage quotidien des entretiens périodiques (spécification 014, contracts/routes.md).

Lancée chaque matin par ``fildeau-recurring.timer`` (``fildeau recurring-requests``), dans un
conteneur éphémère de la version en service : crée la demande de chaque échéance dont le jour de
création est arrivé, une seule fois, et prévient le bureau. Les notifications partent vers les
appareils par le fil de ``push.start`` (non démon) : le processus l'attend avant de finir.

Une ligne ``RESULT`` : des nombres seulement, jamais d'objet, de lieu ni de demandeur. Code 0
sans erreur, 1 si au moins un entretien a échoué (les autres sont traités), 2 si la date est
refusée.
"""

import datetime

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.maintenance import generate


def _day(value: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(value)
    except ValueError as error:
        raise CommandError("Date attendue au format AAAA-MM-JJ.", returncode=2) from error


class Command(BaseCommand):
    help = (
        "Crée les demandes des entretiens périodiques dont le jour de création est arrivé, une "
        "seule fois par échéance, et prévient le bureau."
    )

    def add_arguments(self, parser):
        parser.add_argument("--date", type=_day, help="Jour à traiter (AAAA-MM-JJ, jour suisse).")
        parser.add_argument(
            "--dry-run", action="store_true", help="Affiche ce qui serait créé, n'écrit rien."
        )

    def handle(self, *args, **options):
        today = timezone.localdate()
        day = options["date"] or today
        if day > today + datetime.timedelta(days=1):
            raise CommandError("Date refusée : au plus demain.", returncode=2)
        summary = generate.run(day, dry_run=options["dry_run"])
        if options["dry_run"]:
            self.stdout.write("Essai : rien n'est enregistré.")
            for number, due, created in summary.planned:
                self.stdout.write(
                    f"entretien n° {number} : échéance {due.isoformat()}, "
                    f"demande prévue le {created.isoformat()}"
                )
        self.stdout.write(summary.line())
        if summary.errors:
            raise CommandError("Entretien non traité : voir le journal du serveur.", returncode=1)
