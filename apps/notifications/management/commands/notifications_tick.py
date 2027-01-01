"""Passe de la minute des notifications (spec 004, D-212 ; contracts/routes.md).

Lancée chaque minute par ``fildeau-notifications.timer`` (``fildeau notifications-tick``), dans
un conteneur éphémère de la version en service :

- fermeture des envois d'urgence encore ouverts d'une intervention sortie du planning
  (terminée par l'intervenant, par exemple ; R5) ;
- alerte au bureau des envois sans réponse à l'échéance, une seule fois chacun (FR-021) ;
- envoi aux appareils des notifications créées par la passe, dans ce même processus ;
- puis, à part, le contrôle des retards des chantiers (lot F5, D-223) et ses envois ;
- enfin, dans son propre bloc, les alertes des échéances des véhicules (lot F12, research.md R8) :
  un échec écrit son type et ``RESULT fleet deadlines=failed``, sans changer le code de sortie
  (aucun nouveau motif de surveillance du serveur ; la page des véhicules de la Direction avertit
  quand le dernier contrôle réussi a plus de 26 heures).

Une ligne ``RESULT`` par bloc : des nombres seulement, jamais de nom, d'adresse ni de texte.
La ligne des urgences ne change pas ; celle des retards la suit. Code de sortie 0, même sans
rien à faire ; 3 si le contrôle des retards échoue, après les urgences livrées et leur ligne
écrite (D-273) : le script du serveur garde alors la passe des urgences pour faite.
"""

import logging

from django.core.management.base import BaseCommand, CommandError

from apps.notifications import fleet, push, urgent, worksites

logger = logging.getLogger(__name__)
# Contrôle des retards des chantiers en échec (D-273) : distinct d'une panne des urgences.
LATE_FAILED = 3


class Command(BaseCommand):
    help = (
        "Une passe : fermeture des urgences d'interventions sorties du planning, alerte au "
        "bureau des urgences sans réponse, envoi aux appareils ; puis retards des chantiers."
    )

    def handle(self, *args, **options):
        report = push.Report()
        try:
            with push.deferred() as held:
                urgent.close_finished()
                alerts = urgent.fire_due_alerts()
        finally:
            # Une alerte en échec ne retient pas celles déjà enregistrées (D-903).
            if held:
                report = push.deliver(held)
        self.stdout.write(
            f"RESULT notifications alerts={alerts} pushed={report.sent} failed={report.failed}"
        )
        try:
            with push.deferred() as held:
                late = worksites.notify_late_steps()
            # Leur envoi aussi : une panne ici n'est pas une panne des urgences (D-273).
            report = push.deliver(held) if held else push.Report()
        except Exception as error:
            # Le type seulement : ni texte, ni valeur de la base au journal (D-273).
            logger.error("contrôle des retards des chantiers en échec (%s)", type(error).__name__)
            raise CommandError(
                "contrôle des retards des chantiers en échec", returncode=LATE_FAILED
            ) from None
        self.stdout.write(
            f"RESULT worksites late={late} pushed={report.sent} failed={report.failed}"
        )
        try:
            with push.deferred() as held:
                due = fleet.notify_deadlines()
            report = push.deliver(held) if held else push.Report()
        except Exception as error:
            # Le type seulement (R8) ; le code de sortie ne change pas : urgences et retards déjà
            # livrés, le script du serveur n'a aucun nouveau motif.
            logger.error("contrôle des échéances des véhicules en échec (%s)", type(error).__name__)
            self.stdout.write("RESULT fleet deadlines=failed")
            return
        self.stdout.write(
            f"RESULT fleet deadlines={due} pushed={report.sent} failed={report.failed}"
        )
