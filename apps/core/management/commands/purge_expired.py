import logging
from datetime import timedelta

from axes.models import AccessAttempt, AccessFailureLog, AccessLog
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

RETENTION = timedelta(days=90)
# Un crochet en échec (revue D9 du lot F12) : les suivants tournent, puis la commande finit avec
# ce code ; l'échec se voit au journal du service de sauvegarde, qui n'est pas empêchée.
HOOK_FAILED = 3

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Supprime les sessions expirées et les traces de connexion (django-axes) de plus de "
        "90 jours, puis lance la purge de chaque application qui en a une : méthode "
        "purge_expired() de sa configuration (bons classés sans suite depuis 90 jours, "
        "spec 009). Seules les données dont la durée de conservation est écoulée."
    )

    def handle(self, *args, **options):
        call_command("clearsessions")
        cutoff = timezone.now() - RETENTION
        deleted = 0
        with transaction.atomic():
            for model in (AccessAttempt, AccessLog, AccessFailureLog):
                deleted += model.objects.filter(attempt_time__lt=cutoff).delete()[0]
        self.stdout.write(
            f"Sessions expirées supprimées ; {deleted} trace(s) ancienne(s) supprimée(s)."
        )
        # Crochets des applications : core n'importe aucune d'elles (tests/test_boundaries.py).
        # Chacun est isolé : l'échec de l'un n'empêche pas les suivants (revue D9 du lot F12).
        failed = []
        for config in apps.get_app_configs():
            purge = getattr(config, "purge_expired", None)
            if not callable(purge):
                continue
            try:
                message = purge()
            except Exception as error:
                # L'app et le type seulement : ni texte ni valeur de la base au journal (D-273).
                logger.error(
                    "effacement de la nuit en échec pour %s (%s)",
                    config.label,
                    type(error).__name__,
                )
                failed.append(config.label)
                continue
            if message:
                self.stdout.write(message)
        if failed:
            raise CommandError(
                f"effacement de la nuit en échec pour {', '.join(failed)}", returncode=HOOK_FAILED
            )
