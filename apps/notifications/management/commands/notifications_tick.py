"""Passe de la minute des notifications (spec 004, D-212 ; contracts/routes.md).

Lancée chaque minute par ``fildeau-notifications.timer`` (``fildeau notifications-tick``), dans
un conteneur éphémère de la version en service :

- fermeture des envois d'urgence encore ouverts d'une intervention sortie du planning
  (terminée par l'intervenant, par exemple ; R5) ;
- alerte au bureau des envois sans réponse à l'échéance, une seule fois chacun (FR-021) ;
- envoi aux appareils des notifications créées par la passe, dans ce même processus.

Une ligne ``RESULT`` : des nombres seulement, jamais de nom, d'adresse ni de texte. Code de
sortie 0, même sans rien à faire.
"""

from django.core.management.base import BaseCommand

from apps.notifications import push, urgent


class Command(BaseCommand):
    help = (
        "Une passe : fermeture des urgences d'interventions sorties du planning, alerte au "
        "bureau des urgences sans réponse, envoi aux appareils."
    )

    def handle(self, *args, **options):
        with push.deferred() as held:
            urgent.close_finished()
            alerts = urgent.fire_due_alerts()
        report = push.deliver(held) if held else push.Report()
        self.stdout.write(
            f"RESULT notifications alerts={alerts} pushed={report.sent} failed={report.failed}"
        )
