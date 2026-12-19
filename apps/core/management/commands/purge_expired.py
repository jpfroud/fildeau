from datetime import timedelta

from axes.models import AccessAttempt, AccessFailureLog, AccessLog
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

RETENTION = timedelta(days=90)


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
        for config in apps.get_app_configs():
            purge = getattr(config, "purge_expired", None)
            if callable(purge) and (message := purge()):
                self.stdout.write(message)
